"""Battery health from /sys/class/power_supply.

Linux reports either energy_* (micro-Wh) or charge_* (micro-Ah) depending on
the battery firmware; both give the same health ratio.

charge_test (a job) measures how fast the battery charges. Many laptops hold the battery
below full to make it last longer; the test lifts that limit while it runs and puts it back.
"""
import atexit
import re
import time

from .. import jobs
from ..util import listdir, read, read_int, run, write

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


CONSERVATION = "/sys/bus/platform/drivers/ideapad_acpi"      # Lenovo's "conservation mode" (IdeaPad, Legion, Yoga)


def _conservation_files():
    return [f"{CONSERVATION}/{d}/conservation_mode" for d in listdir(CONSERVATION) if read(f"{CONSERVATION}/{d}/conservation_mode") is not None]


def _saver_on():
    return any(read(f) == "1" for f in _conservation_files())


def explain(status, pct, watts, ac, limit, saver) -> tuple:
    """(good/warn/idle, one line for the technician) about what the battery is doing now."""
    held = "a battery saver that stops charging early to make the battery last longer. This is a setting, not a fault"
    if status == "Charging":
        return "good", f"Charging at {watts} W" if watts else "Charging, but almost no power goes in yet"
    if status == "Full" or (ac and (pct or 0) >= 99):
        return "good", "Full. The laptop runs on the charger"
    if not ac:
        return "idle", f"Running on battery, using {watts} W" if watts else "Running on battery"
    if status == "Discharging" and watts:
        return "warn", f"Plugged in, but the battery still loses {watts} W. The charger is too weak for what the laptop is doing now"
    if saver:
        return "idle", f"Plugged in, resting at {pct}%. Lenovo conservation mode is on: {held}"
    if limit and limit < 100 and (pct or 0) >= limit - 6:
        return "idle", f"Plugged in, resting at {pct}%. Charging is set to stop at {limit}%: {held}"
    if (pct or 0) >= 90:
        return "idle", f"Plugged in, resting at {pct}%. Most laptops start charging again only after the battery drops a few percent"
    return "warn", f"Plugged in, but not charging at {pct}%. Run the charging test below. A battery saver in the BIOS can also cause this"


def charger():
    """What feeds the unit now: {"kind", "text", "max_w"}, or None. Only USB-C chargers say how strong they are."""
    for name in listdir("/sys/class/power_supply"):
        base = f"/sys/class/power_supply/{name}"
        if read(f"{base}/type", "") != "USB" or read(f"{base}/online") in (None, "0"):
            continue
        m = re.search(r"USBC\d+:(\d+)$", name)
        volts, amps = _offer(int(m.group(1)) - 1 if m else None)
        if not volts and "[PD" in (read(f"{base}/usb_type", "") or ""):
            volts, amps = (read_int(f"{base}/voltage_max") or 0) / 1e6, (read_int(f"{base}/current_max") or 0) / 1e6
        watts = round(volts * amps)
        if 5 <= watts <= 250:
            return {"kind": "usbc", "max_w": watts, "text": f"USB-C charger, up to {watts} W ({volts:g} V, {amps:g} A)"}
        return {"kind": "usbc", "max_w": None, "text": "USB-C charger. This unit does not say how strong it is"}
    if any(read(f"/sys/class/power_supply/{n}/type") == "Mains" and read(f"/sys/class/power_supply/{n}/online") == "1"
           for n in listdir("/sys/class/power_supply")):
        return {"kind": "mains", "max_w": None, "text": "Connected. Its strength is not reported, so read the label on the charger"}
    return None


def _offer(port):
    """The strongest fixed voltage the charger in USB-C connector `port` offers: (volts, amps)."""
    best = (0, 0)
    if port is None:
        return best
    caps = f"/sys/class/typec/port{port}-partner/usb_power_delivery/source-capabilities"
    for d in listdir(caps):
        if not d.endswith("fixed_supply"):
            continue
        v, a = (int(re.sub(r"\D", "", read(f"{caps}/{d}/{f}", "") or "") or 0) / 1000 for f in ("voltage", "maximum_current"))
        if v * a > best[0] * best[1]:
            best = (v, a)
    return best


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
        elif kind == "Mains":      # some units list more than one: any of them will do
            ac = bool(ac) or read(f"{base}/online") == "1"
    source = charger()
    ac = True if source else ac
    saver = _saver_on()
    for b in packs:
        b["state"], b["state_text"] = explain(b["status"], b["charge_pct"], b["watts"], ac, b["charge_limit_pct"], saver)
    return {"packs": packs, "ac_online": ac, "charger": source}


# ---------------- charging test ----------------
_lifted = {}         # file -> value to put back


def _lift_limits():
    for f in _conservation_files():
        if read(f) == "1" and write(f, 0):
            _lifted[f] = "1"
    for n in listdir("/sys/class/power_supply"):
        base = f"/sys/class/power_supply/{n}"
        for what, open_value in (("end", 100), ("start", 95)):     # end first: start must stay below it
            f = f"{base}/charge_control_{what}_threshold"
            old = read_int(f)
            if old is not None and old < open_value and write(f, open_value):
                _lifted[f] = str(old)


def restore_limits():
    for f in sorted(_lifted, reverse=True):       # "start" goes back before "end"
        if write(f, _lifted[f]):
            _lifted.pop(f)


atexit.register(restore_limits)


@jobs.register("charge_test")
def charge_test(job, target="", seconds: int = 60):
    """Watches the power going into the battery for a minute."""
    seconds = max(10, min(600, int(seconds)))
    begin = collect()
    if not begin["packs"]:
        return {"verdict": "unknown", "error": "No battery found."}
    if not begin["ac_online"]:
        return {"verdict": "unknown", "error": "No charger is connected. Plug it in, then start again."}
    series, peak, best = [], 0, begin.get("charger")
    try:
        _lift_limits()
        lifted = bool(_lifted)
        started = time.monotonic()
        measuring = None
        while not job.cancelled():
            now = time.monotonic()
            data = collect()
            if not data["ac_online"]:
                return {"verdict": "unknown", "error": "The charger was unplugged during the test."}
            best = data.get("charger") or best
            # what goes in counts as plus, what comes out as minus
            flow = sum((b["watts"] or 0) * {"Charging": 1, "Discharging": -1}.get(b["status"], 0) for b in data["packs"])
            if flow > 0 and measuring is None:
                measuring = now
            if measuring is None and now - started > 25:       # give the laptop time to start charging
                break
            if measuring is not None:
                series.append(round(flow, 1))
                peak = max(peak, flow)
                if now - measuring >= seconds:
                    break
            job.update(progress=min(99, round((now - measuring) / seconds * 100)) if measuring else 0, series=series[-120:],
                       message=f"{flow:.1f} W into the battery" if measuring else "Waiting for charging to start…")
            time.sleep(1)
    finally:
        restore_limits()
    return judge(series, peak, collect(), best, lifted)


def judge(series, peak, data, source, lifted) -> dict:
    pct = max((b["charge_pct"] or 0 for b in data["packs"]), default=0)
    out = {"avg_w": None, "peak_w": None, "charger": (source or {}).get("text", ""), "max_w": (source or {}).get("max_w"),
           "charge_pct": pct, "lifted": lifted, "series": series}
    if not series:
        if pct >= 95:
            return {**out, "verdict": "unknown", "text": f"The battery is at {pct}%, too full to test. Use the laptop on battery until it is below 80%, then test again."}
        return {**out, "verdict": "bad", "text": "The battery did not start charging. Try another charger, then check for a charge limit in the BIOS."}
    avg = sum(series) / len(series)
    out.update(avg_w=round(avg, 1), peak_w=round(peak, 1))
    if avg <= 0.5:
        return {**out, "verdict": "warn", "text": "The charger only just keeps up: the battery hardly gains anything."}
    text = f"Charges at {avg:.0f} W on average, {peak:.0f} W at most."
    if pct >= 80:
        text += " Above 80% every battery charges slower, so test between 20% and 70% to see the full speed."
    elif out["max_w"]:
        text += f" The charger can give up to {out['max_w']} W. The laptop itself uses the rest."
    return {**out, "verdict": "good", "text": text}
