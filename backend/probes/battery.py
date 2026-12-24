"""Battery health from /sys/class/power_supply.

Linux reports either energy_* (micro-Wh) or charge_* (micro-Ah) depending on
the battery firmware; both give the same health ratio.
"""
import re

from ..util import listdir, read, read_int, run

GOOD_PCT = 80
WARN_PCT = 60


def _cycles(n, health):
    """Many batteries do not report a cycle count and Linux shows 0. A worn battery cannot have 0 cycles."""
    if n == 0 and (health is None or health < 97):
        return None
    return n


_dmi = None


def parse_dmi(text: str) -> list:
    """The BIOS's own battery table (dmidecode -t 22): serial number, name and date of manufacture."""
    out = []
    for block in text.split("\n\n"):
        if "Portable Battery" not in block:
            continue
        f = {k.strip(): v.strip() for k, v in (l.split(":", 1) for l in block.splitlines() if ":" in l)}
        out.append({"serial": f.get("SBDS Serial Number") or f.get("Serial Number", ""), "name": f.get("Name", ""),
                    "date": f.get("SBDS Manufacture Date") or f.get("Manufacture Date", "")})
    return out


def _dmi_batteries():
    global _dmi
    if _dmi is None:
        _dmi = parse_dmi(run(["dmidecode", "-t", "22"])[1] or "")
    return _dmi


def _made_on(base, serial):
    """Date of manufacture, only when it certainly belongs to this pack. Empty if nobody says."""
    y, m, d = (read_int(f"{base}/manufacture_{x}") for x in ("year", "month", "day"))
    if y and y > 2000 and m:
        return f"{y}-{m:02d}" + (f"-{d:02d}" if d else "")
    key = (serial or "").strip().lstrip("0").lower()
    for b in _dmi_batteries() if key else []:
        if b["serial"].strip().lstrip("0").lower() == key and re.match(r"^(20\d\d-\d\d-\d\d|\d\d/\d\d/20\d\d)$", b["date"]):
            return b["date"]
    return ""


def _flow(base, unit, status, full, now):
    """(watts going in or out right now, minutes until full or empty)."""
    volts = (read_int(f"{base}/voltage_now") or 0) / 1e6
    power, current = abs(read_int(f"{base}/power_now") or 0) / 1e6, abs(read_int(f"{base}/current_now") or 0) / 1e6
    watts = power or current * volts
    rate = (watts if unit == "Wh" else (current or (power / volts if volts else 0))) * 1e6  # same unit as full/now
    if watts < 0.5 or full is None or now is None or not rate:
        return (round(watts, 1) if watts >= 0.5 else None), None
    left = full - now if status == "Charging" else now if status == "Discharging" else None
    minutes = round(left / rate * 60) if left and left > 0 else None
    return round(watts, 1), minutes if minutes and minutes < 24 * 60 else None


def _note(design, full, cycles):
    if not design or not full:
        return "This battery does not report its capacity, so its health cannot be measured."
    if full == design and (cycles or 0) > 50:
        return "The battery reports the same number for new and now, although it has been used. Do not rely on this health figure."
    if full > design:
        return "Above 100% is normal for a fresh battery: it holds a little more than the label says."
    return ""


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

    status, serial = read(f"{base}/status", "Unknown"), read(f"{base}/serial_number", "")
    cycles = _cycles(read_int(f"{base}/cycle_count"), health)
    watts, minutes = _flow(base, unit, status, full, now)
    return {
        "name": name,
        "present": read(f"{base}/present", "1") == "1",
        "status": status,
        "charge_pct": read_int(f"{base}/capacity"),
        "health_pct": health,
        "verdict": verdict,
        "unit": unit,
        "design": conv(design),
        "full": conv(full),
        "now": conv(now),
        "cycles": cycles,
        "manufacturer": read(f"{base}/manufacturer", ""),
        "model": read(f"{base}/model_name", ""),
        "serial": serial,
        "technology": read(f"{base}/technology", ""),
        "voltage_v": (lambda v: round(v / 1_000_000, 2) if v else None)(read_int(f"{base}/voltage_now")),
        "design_voltage_v": (lambda v: round(v / 1_000_000, 2) if v else None)(read_int(f"{base}/voltage_min_design")),
        "watts": watts,
        "minutes": minutes,
        "made_on": _made_on(base, serial),
        "charge_limit_pct": read_int(f"{base}/charge_control_end_threshold"),
        "note": _note(design, full, cycles),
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
