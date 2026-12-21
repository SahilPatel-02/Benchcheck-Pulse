"""Battery health from /sys/class/power_supply.

Linux reports either energy_* (micro-Wh) or charge_* (micro-Ah) depending on
the battery firmware; both give the same health ratio.
"""
from ..util import listdir, read, read_int

GOOD_PCT = 80
WARN_PCT = 60


def _cycles(n, health):
    """Many batteries do not report a cycle count and Linux shows 0. A worn battery cannot have 0 cycles."""
    if n == 0 and (health is None or health < 97):
        return None
    return n


def _pack(name):
    base = f"/sys/class/power_supply/{name}"
    if read(f"{base}/energy_full_design") is not None:
        unit, design, full, now = "Wh", read_int(f"{base}/energy_full_design"), read_int(f"{base}/energy_full"), read_int(f"{base}/energy_now")
    else:
        unit, design, full, now = "mAh", read_int(f"{base}/charge_full_design"), read_int(f"{base}/charge_full"), read_int(f"{base}/charge_now")

    def conv(v):
        if v is None:
            return None
        return round(v / 1_000_000, 1) if unit == "Wh" else round(v / 1000)

    health = round(full / design * 100, 1) if design and full else None
    if health is None:
        verdict = "unknown"
    elif health >= GOOD_PCT:
        verdict = "good"
    elif health >= WARN_PCT:
        verdict = "warn"
    else:
        verdict = "bad"

    return {
        "name": name,
        "present": read(f"{base}/present", "1") == "1",
        "status": read(f"{base}/status", "Unknown"),
        "charge_pct": read_int(f"{base}/capacity"),
        "health_pct": health,
        "verdict": verdict,
        "unit": unit,
        "design": conv(design),
        "full": conv(full),
        "now": conv(now),
        "cycles": _cycles(read_int(f"{base}/cycle_count"), health),
        "manufacturer": read(f"{base}/manufacturer", ""),
        "model": read(f"{base}/model_name", ""),
        "serial": read(f"{base}/serial_number", ""),
        "technology": read(f"{base}/technology", ""),
        "voltage_v": (lambda v: round(v / 1_000_000, 2) if v else None)(read_int(f"{base}/voltage_now")),
    }


def collect():
    packs, ac = [], None
    for name in listdir("/sys/class/power_supply"):
        base = f"/sys/class/power_supply/{name}"
        kind = read(f"{base}/type", "")
        if kind == "Battery" and read(f"{base}/scope", "") != "Device":  # skip pen/mouse batteries
            packs.append(_pack(name))
        elif kind == "Mains":
            ac = read(f"{base}/online") == "1"
    return {"packs": packs, "ac_online": ac}
