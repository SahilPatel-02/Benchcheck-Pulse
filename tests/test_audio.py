"""Sound tests: the parts that can be checked without a sound card."""
import array
import json
import wave

from backend.probes import audio


def test_judge_levels():
    assert audio.judge(-90, -95)["verdict"] == "bad"
    assert audio.judge(-55, -60)["verdict"] == "warn"
    assert audio.judge(-20, -30)["verdict"] == "good"


def test_chunk_level_silence_and_loud():
    assert audio.chunk_level(b"") == (0, 0.0)
    quiet = array.array("h", [0] * 100).tobytes()
    assert audio.chunk_level(quiet)[0] == 0
    loud = array.array("h", [20000, -20000] * 50).tobytes()
    peak, rms = audio.chunk_level(loud)
    assert peak == 20000 and 19000 < rms <= 20000
    assert audio.db(32768) == 0.0 and audio.db(0) < -90


def test_tone_is_stereo_and_one_sided(tmp_path):
    for channel in ("left", "right", "both"):
        p = audio.make_tone(str(tmp_path / f"{channel}.wav"), channel, seconds=0.3)
        with wave.open(p) as w:
            assert w.getnchannels() == 2 and w.getframerate() == audio.RATE
            a = array.array("h")
            a.frombytes(w.readframes(w.getnframes()))
        left, right = a[0::2], a[1::2]
        assert (max(left) > 5000) == (channel in ("left", "both"))
        assert (max(right) > 5000) == (channel in ("right", "both"))


def test_mixer_controls_parsing():
    listing = "Simple mixer control 'Master',0\nSimple mixer control 'Headphone',0\nSimple mixer control 'Capture',0\n"
    assert audio.mixer_controls(listing) == [("Master", "0"), ("Headphone", "0"), ("Capture", "0")]


def test_list_devices_reads_pactl_json(monkeypatch):
    sinks = [{"name": "alsa_out", "description": "Built-in Audio Speaker", "mute": True,
              "volume": {"front-left": {"value_percent": "40%"}, "front-right": {"value_percent": "45%"}},
              "active_port": "speaker", "ports": [{"name": "speaker", "description": "Speaker", "availability": "unknown"}]}]
    sources = [{"name": "alsa_in", "description": "Built-in Audio Mic", "mute": False, "volume": {}, "ports": []},
               {"name": "alsa_out.monitor", "description": "Monitor of Speaker", "mute": False, "volume": {}, "ports": []}]

    def fake_run(cmd, timeout=None, **kw):
        if cmd[:2] == ["pactl", "--format=json"]:
            return 0, json.dumps(sinks if cmd[-1] == "sinks" else sources), ""
        if cmd[:2] == ["pactl", "get-default-sink"]:
            return 0, "alsa_out\n", ""
        if cmd[:2] == ["pactl", "get-default-source"]:
            return 0, "alsa_in\n", ""
        return 0, "card 0: PCH", ""
    monkeypatch.setattr(audio, "run", fake_run)
    d = audio.list_devices()
    assert d["server"] and d["default_sink"] == "alsa_out"
    assert d["sinks"][0]["volume_pct"] == 45 and d["sinks"][0]["mute"] is True
    assert [s["name"] for s in d["sources"]] == ["alsa_in"]          # the monitor is not a microphone
