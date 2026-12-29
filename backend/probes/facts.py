"""One or two short facts per part for the dashboard tiles, all read without starting a test."""
import re

from ..util import exists, listdir, read, run
from . import cameras, gps, radios

_wifi = None


def parse_wifi(phy_text: str, kernel_log: str) -> dict:
    """Wi-Fi generation from what the radio supports (iw phy), and the card's name where the driver logs it."""
    has = lambda word: re.search(word, phy_text or "") is not None  # noqa: E731
    six = re.search(r"\* (59[5-9]\d|6\d\d\d|70\d\d)(\.\d)? MHz", phy_text or "") is not None
    if has(r"EHT (Iftypes|MAC|PHY)"):
        gen = "Wi-Fi 7"
    elif has(r"HE (Iftypes|MAC|PHY)"):
        gen = "Wi-Fi 6E" if six else "Wi-Fi 6"
    elif has(r"VHT Capabilities"):
        gen = "Wi-Fi 5"
    else:
        gen = "Wi-Fi 4" if has(r"HT20|HT40") else "Wi-Fi"
    m = re.search(r"iwlwifi [^:]+:\S+: Detected (Intel\S* [^,\n]+)", kernel_log or "")
    card = re.sub(r"\((R|TM)\)", "", m.group(1)) if m else ""
    card = re.sub(r"\s*\b(160MHz|320MHz|REV=\S+|Wireless|Wi-Fi \w+)\b", "", card)
    return {"gen": gen, "card": " ".join(card.split())}


def wifi() -> dict:
    global _wifi
    names = radios.wifi_interfaces()
    if not names:
        return {}
    if _wifi is None:
        found = parse_wifi(run(["iw", "phy"])[1], run(["dmesg"])[1])
        found["card"] = found["card"] or radios._chip_name(names[0])
        if not found["card"]:
            return found                # the name may not be known yet: look again next time
        _wifi = found
    return _wifi


def sound() -> str:
    """The sound chip, for example 'Realtek ALC287'. HDMI sound of the graphics chip does not count."""
    for card in listdir("/proc/asound"):
        for c in listdir(f"/proc/asound/{card}") if re.match(r"^card\d+$", card) else []:
            if c.startswith("codec#"):
                m = re.search(r"^Codec: (.+)$", read(f"/proc/asound/{card}/{c}", "") or "", re.M)
                if m and not re.search(r"HDMI|Display", m.group(1), re.I) and not re.match(r"Nvidia|Intel|ATI|AMD", m.group(1), re.I):
                    return m.group(1).strip()
    m = re.search(r"\]: \S+ - (.+)", "\n".join(l for l in (read("/proc/asound/cards", "") or "").splitlines() if "HDMI" not in l))
    return m.group(1).strip() if m else ""


def collect() -> dict:
    modem = any(n.startswith("ww") for n in listdir("/sys/class/net")) or bool(listdir("/sys/class/wwan"))
    return {"wifi": wifi(), "bluetooth": any(re.match(r"^hci\d+$", a) for a in listdir("/sys/class/bluetooth")), "modem": modem,
            "gps": bool(gps.serial_ports_used) or exists("/sys/class/gnss/gnss0"),
            "cameras": cameras.collect(), "sound": sound()}
