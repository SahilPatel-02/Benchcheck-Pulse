"""CPU stress test with temperature, clock speed, fan and throttling readings.

stress-ng loads every CPU core to 100% and checks its own arithmetic (--verify), so a CPU
that computes wrong answers under heat fails. While it runs we read, every 2 seconds:
  * CPU temperature  (hwmon coretemp / k10temp, else thermal zones)
  * average clock speed  (cpufreq)
  * fan speed  (hwmon fan*_input, if the laptop reports it)
  * throttle counters  (Intel: how often the CPU slowed itself down because it was too hot)
Bad cooling (dried thermal paste, blocked vents, dead fan) shows up as high temperature,
throttling, or falling clock speed.
"""
import re
import shutil
import subprocess
import time

from .. import jobs
from ..util import listdir, read, read_int

CPU_HWMON = ("coretemp", "k10temp", "zenpower", "cpu_thermal")
CPU_ZONES = ("x86_pkg_temp", "cpu", "acpitz")
HOT_C = 95   # warn at or above this
MAX_C = 100  # fail at or above this (or the sensor's own critical limit)


def read_sensors() -> dict:
    """One reading: {"temp_c", "crit_c", "fans_rpm": [..], "freq_mhz", "throttle"}."""
    temp = crit = None
    fans = []
    for h in listdir("/sys/class/hwmon"):
        base = f"/sys/class/hwmon/{h}"
        name = read(f"{base}/name", "") or ""
        files = listdir(base)
        for f in files:
            if re.fullmatch(r"fan\d+_input", f):
                v = read_int(f"{base}/{f}")
                if v is not None:
                    fans.append(v)
        if name in CPU_HWMON:
            for f in files:
                if re.fullmatch(r"temp\d+_input", f):
                    v = read_int(f"{base}/{f}")
                    if v is not None and (temp is None or v / 1000 > temp):
                        temp = round(v / 1000, 1)
                        c = read_int(f"{base}/{f.replace('_input', '_crit')}")
                        crit = round(c / 1000) if c else crit
    if temp is None:
        for z in listdir("/sys/class/thermal"):
            if not z.startswith("thermal_zone"):
                continue
            t = (read(f"/sys/class/thermal/{z}/type", "") or "").lower()
            v = read_int(f"/sys/class/thermal/{z}/temp")
            if v and any(t.startswith(k) for k in CPU_ZONES) and (temp is None or v / 1000 > temp):
                temp = round(v / 1000, 1)

    freqs, throttle = [], 0
    for c in listdir("/sys/devices/system/cpu"):
        if not re.fullmatch(r"cpu\d+", c):
            continue
        base = f"/sys/devices/system/cpu/{c}"
        f = read_int(f"{base}/cpufreq/scaling_cur_freq")
        if f:
            freqs.append(f)
        throttle += read_int(f"{base}/thermal_throttle/core_throttle_count", 0) or 0
    return {"temp_c": temp, "crit_c": crit, "fans_rpm": fans,
            "freq_mhz": round(sum(freqs) / len(freqs) / 1000) if freqs else None,
            "throttle": throttle}


def judge(samples: list, rc, has_fan_sensor: bool) -> dict:
    """Turn the readings into a verdict with reasons a tech can read."""
    temps = [s["temp_c"] for s in samples if s.get("temp_c") is not None]
    freqs = [s["freq_mhz"] for s in samples if s.get("freq_mhz")]
    crit = next((s["crit_c"] for s in samples if s.get("crit_c")), None)
    fan_max = max((max(s["fans_rpm"]) for s in samples if s.get("fans_rpm")), default=None)
    throttled = (samples[-1]["throttle"] - samples[0]["throttle"]) if samples else 0
    r = {
        "max_temp_c": max(temps) if temps else None,
        "idle_temp_c": temps[0] if temps else None,
        "crit_c": crit,
        "max_freq_mhz": max(freqs) if freqs else None,
        "min_freq_mhz": min(freqs[len(freqs) // 4:]) if len(freqs) > 4 else (min(freqs) if freqs else None),
        "max_fan_rpm": fan_max,
        "throttle_events": throttled,
        "reasons": [],
    }
    bad, warn = [], []
    if rc not in (0, None):
        bad.append(f"stress-ng reported errors (exit code {rc}): the CPU may be computing wrong results")
    limit = min(MAX_C, crit) if crit else MAX_C
    if r["max_temp_c"] is not None:
        if r["max_temp_c"] >= limit:
            bad.append(f"reached {r['max_temp_c']} °C (limit {limit} °C): cooling is not working")
        elif r["max_temp_c"] >= HOT_C:
            warn.append(f"ran hot: {r['max_temp_c']} °C. Check vents, fan and thermal paste")
    else:
        warn.append("no CPU temperature sensor found, so heat could not be checked")
    if throttled > 0:
        warn.append(f"CPU slowed itself down {throttled} times because of heat (throttling)")
    if has_fan_sensor and not fan_max:
        warn.append("fan reported 0 RPM the whole time: fan may be dead or unplugged")
    r["reasons"] = bad + warn
    r["verdict"] = "bad" if bad else "warn" if warn else "good"
    return r


@jobs.register("cpu")
def run(job: jobs.Job, target: str = "", seconds: int = 300):
    if shutil.which("stress-ng") is None:
        return {"verdict": "unknown", "error": "stress-ng is not installed"}
    seconds = max(10, min(int(seconds), 3600))
    samples = [dict(read_sensors(), t=0)]
    has_fan = bool(samples[0]["fans_rpm"])
    job.update(samples=samples)
    job.proc = subprocess.Popen(
        ["stress-ng", "--cpu", "0", "--cpu-method", "all", "--verify",
         "--timeout", f"{seconds}s", "--metrics-brief"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    while job.proc.poll() is None:
        time.sleep(2)
        s = dict(read_sensors(), t=round(time.time() - t0))
        samples.append(s)
        del samples[:-1800]  # one hour at 2 s
        temp = f"{s['temp_c']} °C" if s["temp_c"] is not None else "? °C"
        freq = f" · {s['freq_mhz']} MHz" if s["freq_mhz"] else ""
        fan = f" · fan {max(s['fans_rpm'])} RPM" if s["fans_rpm"] else ""
        job.update(progress=min(99, round(100 * s["t"] / seconds)), message=f"{temp}{freq}{fan}", samples=samples)
    out = job.proc.stdout.read() or ""
    rc = job.proc.returncode
    if job.cancelled():
        r = judge(samples, None, has_fan)
        r.update(verdict="unknown", note=f"stopped after {samples[-1]['t']} s")
        return r
    r = judge(samples, rc, has_fan)
    r["seconds"] = seconds
    r["output_tail"] = out.strip().splitlines()[-6:]
    job.update(message="; ".join(r["reasons"]) or f"OK, max {r['max_temp_c']} °C")
    return r
