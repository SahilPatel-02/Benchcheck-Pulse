"""Speaker and microphone tests that run in the backend, not in the browser.

The browser's audio needs a login session that Pulse does not have, so sound is played and
recorded here, through the system's PipeWire (started by pulse-audio.service). The same
tools work for the laptop's own speakers, headphones in the jack, and any USB headset.

  list_devices()  what outputs and inputs exist, with volume and mute state
  prepare()       unmute and raise volumes (many laptops boot with everything muted)
  tone job        plays a short, soft tune on the left, right or both speakers
  mic job         records for a few seconds, with a live level, and judges the result
  playback job    plays the last recording back through the speakers
"""
import array
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave

from .. import jobs
from ..util import run

RATE = 48000
REC_RATE = 16000
REC_FILE = os.path.join(tempfile.gettempdir(), "pulse-mic.wav")

PLAYBACK_CONTROLS = ("master", "speaker", "headphone", "pcm", "front", "line out", "bass speaker", "digital", "speaker front", "lineout")
CAPTURE_CONTROLS = ("capture", "mic", "internal mic", "front mic", "rear mic", "headset mic", "digital", "dmic", "line")


# ---------------- finding the devices ----------------

def _json(cmd):
    rc, out, _ = run(cmd, timeout=10)
    try:
        return json.loads(out) if rc == 0 else []
    except json.JSONDecodeError:
        return []


def _volume_pct(d):
    """Loudest channel as a whole number, from pactl's {"front-left": {"value_percent": "85%"}, ...}."""
    pcts = []
    for v in (d.get("volume") or {}).values():
        try:
            pcts.append(float(str(v.get("value_percent", "")).rstrip("%")))
        except ValueError:
            continue
    return round(max(pcts)) if pcts else None


def _device(d):
    return {"name": d.get("name"), "description": d.get("description") or d.get("name"), "mute": bool(d.get("mute")),
            "volume_pct": _volume_pct(d), "port": d.get("active_port"),
            "ports": [{"name": p.get("name"), "description": p.get("description"), "available": p.get("availability", "")}
                      for p in d.get("ports", [])]}


def alsa_cards() -> str:
    """The sound chips the kernel found (for the 'no sound device' help text)."""
    parts = []
    for cmd in (["aplay", "-l"], ["arecord", "-l"]):
        rc, out, err = run(cmd, timeout=5)
        parts.append((out or err).strip())
    return "\n".join(p for p in parts if p)


def list_devices() -> dict:
    sinks = [_device(d) for d in _json(["pactl", "--format=json", "list", "sinks"])]
    sources = [_device(d) for d in _json(["pactl", "--format=json", "list", "sources"]) if not str(d.get("name", "")).endswith(".monitor")]
    _, ds, _ = run(["pactl", "get-default-sink"], timeout=5)
    _, dsrc, _ = run(["pactl", "get-default-source"], timeout=5)
    server_up = bool(sinks or sources) or run(["pactl", "info"], timeout=5)[0] == 0
    return {"server": server_up, "sinks": sinks, "sources": sources,
            "default_sink": ds.strip(), "default_source": dsrc.strip(), "cards": alsa_cards()}


# ---------------- unmuting ----------------

def mixer_controls(card_listing: str):
    return re.findall(r"Simple mixer control '([^']+)',(\d+)", card_listing)


_volume_set = set()      # outputs that already got the starting volume: after that the slider decides


def prepare(sink: str = "", source: str = "") -> list:
    """Unmute the sound chip's mixers and set sensible volumes. Returns what was changed."""
    changed = []
    if shutil.which("amixer"):
        _, cards, _ = run(["aplay", "-l"], timeout=5)
        for n in sorted(set(re.findall(r"^card (\d+):", cards, re.M))):
            _, listing, _ = run(["amixer", "-c", n, "scontrols"], timeout=5)
            for name, idx in mixer_controls(listing):
                low = name.lower()
                if low in PLAYBACK_CONTROLS:
                    run(["amixer", "-c", n, "-q", "sset", f"{name},{idx}", "90%", "unmute"], timeout=5)
                    changed.append(f"card {n}: {name} unmuted")
                elif low in CAPTURE_CONTROLS:
                    run(["amixer", "-c", n, "-q", "sset", f"{name},{idx}", "80%", "cap", "unmute"], timeout=5)
                    changed.append(f"card {n}: {name} capture on")
    if shutil.which("pactl"):
        run(["pactl", "set-sink-mute", sink or "@DEFAULT_SINK@", "0"], timeout=5)
        if sink not in _volume_set:
            _volume_set.add(sink)
            run(["pactl", "set-sink-volume", sink or "@DEFAULT_SINK@", "70%"], timeout=5)
        run(["pactl", "set-source-mute", source or "@DEFAULT_SOURCE@", "0"], timeout=5)
        run(["pactl", "set-source-volume", source or "@DEFAULT_SOURCE@", "90%"], timeout=5)
        changed.append("sound server: output and input unmuted")
    return changed


def set_volume(percent: float, sink: str = "") -> bool:
    percent = max(0, min(100, int(percent)))
    _volume_set.update({"", sink})
    run(["pactl", "set-sink-mute", sink or "@DEFAULT_SINK@", "0"], timeout=5)
    rc, _, _ = run(["pactl", "set-sink-volume", sink or "@DEFAULT_SINK@", f"{percent}%"], timeout=5)
    return rc == 0


# ---------------- making a tone ----------------

# A short, calm tune: (start in seconds, pitch in Hz). Middle register, so small laptop speakers play it
# well and it is not sharp to listen to.
TUNE = [(0.0, 261.6), (0.35, 329.6), (0.7, 392.0), (1.05, 523.3), (1.4, 392.0), (1.4, 261.6)]
OVERTONES = ((1, 1.0), (2, 0.28), (3, 0.08))      # soft, like a marimba
RING = 1.3                                        # how long a note rings, in seconds


def make_tone(path: str, channel: str = "both", seconds: float = 2.9) -> str:
    """The test tune as a stereo WAV. channel: left | right | both."""
    n = int(RATE * seconds)
    mix = [0.0] * n
    for start, pitch in TUNE:
        first = int(start * RATE)
        for i in range(min(int(RING * RATE), n - first)):
            t = i / RATE
            env = min(1.0, t / 0.012) * math.exp(-4.0 * t) * min(1.0, (RING - t) / 0.1)
            mix[first + i] += env * sum(a * math.sin(2 * math.pi * pitch * k * t) for k, a in OVERTONES)
    fade = int(RATE * 0.05)
    peak = max(map(abs, mix)) or 1.0
    left, right = channel in ("left", "both"), channel in ("right", "both")
    data = array.array("h")
    for i, x in enumerate(mix):
        v = int(32767 * 0.6 * x / peak * min(1.0, (n - i) / fade))
        data.append(v if left else 0)
        data.append(v if right else 0)
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    return path


def _player(path: str, sink: str = ""):
    """The first available way to play a WAV file, best first."""
    if shutil.which("paplay"):
        return ["paplay"] + ([f"--device={sink}"] if sink else []) + [path]
    if shutil.which("pw-play"):
        return ["pw-play"] + ([f"--target={sink}"] if sink else []) + [path]
    if shutil.which("aplay"):
        return ["aplay", "-q", path]
    return None


def _play(job, path, sink=""):
    cmd = _player(path, sink)
    if cmd is None:
        raise RuntimeError("no audio player installed (paplay, pw-play or aplay)")
    job.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    err = job.proc.communicate(timeout=30)[1]
    if job.proc.returncode not in (0, None) and not job.cancelled():
        raise RuntimeError((err or f"{cmd[0]} failed").strip()[-300:])


@jobs.register("tone")
def tone(job: jobs.Job, target: str = "both", sink: str = ""):
    """target = left | right | both"""
    channel = target if target in ("left", "right", "both") else "both"
    steps = prepare(sink=sink)
    job.update(message=f"Playing on the {channel} speaker{'s' if channel == 'both' else ''}…")
    path = os.path.join(tempfile.gettempdir(), f"pulse-tone-{channel}.wav")
    if not os.path.exists(path):
        make_tone(path, channel)
    _play(job, path, sink)
    return {"verdict": "good", "played": channel, "prepared": steps}


@jobs.register("playback")
def playback(job: jobs.Job, target: str = "", sink: str = ""):
    if not os.path.exists(REC_FILE):
        return {"verdict": "unknown", "error": "nothing recorded yet"}
    job.update(message="Playing the recording…")
    _play(job, REC_FILE, sink)
    return {"verdict": "good"}


# ---------------- recording ----------------

def db(x: float) -> float:
    return round(20 * math.log10(max(x, 1) / 32768), 1)


def chunk_level(raw: bytes):
    """(peak, rms) of 16-bit mono samples."""
    if not raw:
        return 0, 0.0
    a = array.array("h")
    a.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    peak = max(max(a), -min(a))
    rms = math.sqrt(sum(v * v for v in a) / len(a))
    return peak, rms


def judge(peak_db: float, rms_db: float) -> dict:
    if peak_db < -70:
        return {"verdict": "bad", "text": "Silence: the microphone picked up nothing. It may be muted, disconnected or dead."}
    if peak_db < -45:
        return {"verdict": "warn", "text": "Very quiet. Speak close to the microphone. If it stays this low the microphone may be weak."}
    return {"verdict": "good", "text": "The microphone works."}


@jobs.register("mic")
def mic(job: jobs.Job, target: str = "", seconds: int = 4, source: str = ""):
    steps = prepare(source=source)
    if not shutil.which("parec"):
        return {"verdict": "unknown", "error": "parec (sound recording) is not installed"}
    seconds = max(1, min(int(seconds), 30))
    cmd = ["parec", "--format=s16le", f"--rate={REC_RATE}", "--channels=1", "--raw"] + ([f"--device={source}"] if source else [])
    job.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    job.update(message="Recording… speak or tap near the microphone", level_db=-90)
    chunk_bytes = REC_RATE // 10 * 2
    pcm = bytearray()
    peak_all = 0
    t0 = time.time()
    while time.time() - t0 < seconds and not job.cancelled():
        raw = job.proc.stdout.read(chunk_bytes)
        if not raw:
            break
        pcm += raw
        peak, rms = chunk_level(raw)
        peak_all = max(peak_all, peak)
        job.update(level_db=db(rms), peak_db=db(peak), progress=min(99, round(100 * (time.time() - t0) / seconds)))
    job.proc.terminate()
    err = (job.proc.stderr.read() or b"").decode(errors="replace").strip()
    if not pcm:
        return {"verdict": "unknown", "error": err[-300:] or "no sound data arrived from the microphone"}
    with wave.open(REC_FILE, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(REC_RATE)
        w.writeframes(bytes(pcm))
    _, rms_all = chunk_level(bytes(pcm))
    r = judge(db(peak_all), db(rms_all))
    job.update(message=r["text"])
    return {"verdict": r["verdict"], "text": r["text"], "peak_db": db(peak_all), "rms_db": db(rms_all),
            "seconds": round(len(pcm) / 2 / REC_RATE, 1), "prepared": steps}
