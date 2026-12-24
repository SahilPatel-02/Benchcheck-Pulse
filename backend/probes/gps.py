"""GPS: which receivers the unit has, which chip they are, and what they really receive.

A unit can have a dedicated GPS chip (on the CF-33 a u-blox M8N), GPS inside the mobile data
modem, or both. Every receiver found is listed. The position always comes from satellites
through that chip: Pulse never works out a location from Wi-Fi or the internet.
"""
import glob
import json
import os
import re
import threading
import time

from ..util import p, read, read_int, run

try:
    import serial  # pyserial
except ImportError:
    serial = None

# USB makers of mobile data modems. Their GPS is part of the modem.
MODEM_VENDORS = {"1199": "Sierra Wireless", "2c7c": "Quectel", "1bc7": "Telit", "12d1": "Huawei", "2cb7": "Fibocom",
                 "05c6": "Qualcomm", "1e2d": "Cinterion", "19d2": "ZTE", "1e0e": "SIMCom", "0bdb": "Ericsson", "413c": "Dell Wireless"}
SYSTEMS = {"GP": "GPS", "GL": "GLONASS", "GA": "Galileo", "GB": "BeiDou", "BD": "BeiDou", "GQ": "QZSS"}
UBLOX_HW = {"00040005": "u-blox 5", "00040007": "u-blox 6", "00070000": "u-blox 7", "00080000": "u-blox M8", "00190000": "u-blox F9", "000A0000": "u-blox M10"}
UBX_WHO = b"\xb5\x62\x0a\x04\x00\x00\x0e\x34"      # u-blox: "which chip and firmware are you?"
PMTK_WHO = b"$PMTK605*31\r\n"                      # the same question for MediaTek chips
NMEA_RE = re.compile(rb"\$([A-Z]{5}[^$*\r\n]*)\*([0-9A-Fa-f]{2})")

serial_ports_used = set()  # internal serial ports that turned out to be a GPS (the port test skips them)
_lock = threading.Lock()   # two readers on one serial port would each get half of the data


def sentences(raw: bytes) -> list:
    """Complete NMEA sentences whose checksum is right, as lists of fields."""
    out = []
    for body, check in NMEA_RE.findall(raw):
        total = 0
        for b in body:
            total ^= b
        if total == int(check, 16):
            out.append(body.decode("ascii", "replace").split(","))
    return out


def _degrees(value: str, hemisphere: str):
    m = re.match(r"^(\d+)(\d{2}\.\d+)$", value)
    if not m:
        return None
    deg = int(m.group(1)) + float(m.group(2)) / 60
    return round(-deg if hemisphere in ("S", "W") else deg, 6)


def summarise(rows: list) -> dict:
    """What the receiver knows: position, time, and the satellites of each system."""
    out = {"fix": False, "satellites": 0, "used": 0, "lat": None, "lon": None, "altitude_m": None, "utc": "", "systems": [], "best_signal": None}
    views, signals = {}, []
    for f in rows:
        talker, kind = f[0][:2], f[0][2:]
        if kind == "GGA" and len(f) > 9:
            out["fix"] = f[6] not in ("", "0")
            out["used"] = int(f[7]) if f[7].isdigit() else 0
            if out["fix"]:
                out["lat"], out["lon"] = _degrees(f[2], f[3]), _degrees(f[4], f[5])
                out["altitude_m"] = f[9] or None
        elif kind == "RMC" and len(f) > 9 and len(f[1]) >= 6 and len(f[9]) == 6:
            out["utc"] = f"20{f[9][4:6]}-{f[9][2:4]}-{f[9][:2]} {f[1][:2]}:{f[1][2:4]} UTC"
        elif kind == "GSV" and len(f) > 3 and f[3].isdigit():
            views[talker] = int(f[3])
            signals += [int(x) for x in f[7::4] if x.isdigit()]
    out["satellites"] = sum(views.values()) or out["used"]
    out["systems"] = [f"{SYSTEMS.get(t, t)} {n}" for t, n in views.items() if n]
    out["best_signal"] = max(signals) if signals else None
    return out


def ublox_version(raw: bytes):
    """(chip, firmware) from a u-blox answer (UBX-MON-VER), or None."""
    at = raw.find(b"\xb5\x62\x0a\x04")
    if at < 0 or len(raw) < at + 6:
        return None
    size = int.from_bytes(raw[at + 4:at + 6], "little")
    body = raw[at + 6:at + 6 + size]
    if size < 40 or len(body) < size:
        return None
    texts = [t.split(b"\0")[0].decode("ascii", "replace").strip() for t in
             [body[:30], body[30:40]] + [body[i:i + 30] for i in range(40, size, 30)]]
    module = next((t[4:] for t in texts[2:] if t.startswith("MOD=")), "")
    family = UBLOX_HW.get(texts[1].upper(), "u-blox")
    firmware = next((t[6:] for t in texts[2:] if t.startswith("FWVER=")), texts[0])
    return (f"{family} ({module})" if module else family), firmware


def _usb_parent(dev: str) -> dict:
    path = os.path.realpath(p(f"/sys/class/tty/{os.path.basename(dev)}/device"))
    while len(path) > 5:
        if os.path.exists(os.path.join(path, "idVendor")):
            return {k: (read(os.path.join(path, f)) or "").strip() for k, f in
                    (("vendor", "idVendor"), ("maker", "manufacturer"), ("product", "product"))}
        path = os.path.dirname(path)
    return {}


def _candidates(internal_only=False) -> list:
    """[(device, usb details, speeds to try)]"""
    uarts = [d for d in sorted(glob.glob("/dev/ttyS[0-9]")) if (read_int(f"/sys/class/tty/{os.path.basename(d)}/type", 0) or 0) != 0]
    rows = [(d, {}, (9600, 115200, 4800, 38400)) for d in uarts]
    if internal_only:
        return rows
    first = [(d, {}, (9600,)) for d in sorted(glob.glob("/dev/gnss[0-9]*"))]
    for d in sorted(glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*")):
        usb = _usb_parent(d)
        real_usb = "ttyACM" in d or usb.get("vendor") in MODEM_VENDORS  # the speed setting has no effect on these
        first.append((d, usb, (9600,) if real_usb else (9600, 115200, 4800)))
    return first + rows


def _listen(port, seconds: float, enough=None) -> bytes:
    raw, end = b"", time.time() + seconds
    while time.time() < end:
        raw += port.read(512)
        if enough and enough(raw):
            break
    return raw


def _open(dev, baud):
    return serial.Serial(dev, baud, timeout=0.2, write_timeout=1)


def _read_receiver(dev, usb, bauds):
    for baud in bauds:
        try:
            with _open(dev, baud) as port:
                raw = _listen(port, 1.6, lambda r: len(sentences(r)) >= 2)
                if not sentences(raw):
                    continue
                vendor = usb.get("vendor", "")
                chip, firmware = "", ""
                if vendor not in MODEM_VENDORS:  # never send GPS questions to a modem
                    try:
                        port.write(UBX_WHO)
                        port.write(PMTK_WHO)
                    except (OSError, serial.SerialException):
                        pass
                raw += _listen(port, 3.5)
                rows = sentences(raw)
                who = ublox_version(raw)
                if who:
                    chip, firmware = who
                elif b"$PMTK705," in raw:
                    fields = raw.split(b"$PMTK705,", 1)[1].split(b"*")[0].decode("ascii", "replace").split(",")
                    chip, firmware = f"MediaTek {fields[2] if len(fields) > 2 else ''}".strip(), fields[0]
                elif vendor == "1546":
                    chip = f"u-blox {usb.get('product', '')}".strip()
                return {"dev": dev, **_where(dev, usb), "chip": chip or usb.get("product") or "Did not say its name",
                        "firmware": firmware, **summarise(rows)}
        except (OSError, serial.SerialException):
            return None
    return None


def _where(dev, usb) -> dict:
    vendor = usb.get("vendor", "")
    if vendor in MODEM_VENDORS:
        return {"kind": "modem", "where": f"Inside the {usb.get('maker') or MODEM_VENDORS[vendor]} mobile data modem"}
    if usb:
        return {"kind": "chip", "where": "Separate GPS chip, connected by USB"}
    return {"kind": "chip", "where": "Separate GPS chip, wired inside the unit"}


def _modem_gps() -> list:
    """GPS that a modem only offers through its own control channel (no serial port)."""
    out = []
    try:
        paths = json.loads(run(["mmcli", "-L", "-J"], timeout=10)[1] or "{}").get("modem-list", [])
    except json.JSONDecodeError:
        return out
    for path in paths:
        try:
            status = json.loads(run(["mmcli", "-m", path, "--location-status", "-J"], timeout=10)[1])["modem"]["location"]
            if "gps-nmea" not in (status.get("capabilities") or []):
                continue
            generic = json.loads(run(["mmcli", "-m", path, "-J"], timeout=10)[1])["modem"]["generic"]
            name = f"{generic.get('manufacturer', '')} {generic.get('model', '')}".strip()
            entry = {"dev": path, "kind": "modem", "where": "Inside the mobile data modem", "chip": name, "firmware": generic.get("revision", "")}
            rc, _, _ = run(["mmcli", "-m", path, "--location-enable-gps-nmea"], timeout=15)
            if rc != 0:
                out.append({**entry, **summarise([]), "silent": True})
                continue
            time.sleep(6)
            gps = json.loads(run(["mmcli", "-m", path, "--location-get", "-J"], timeout=10)[1])["modem"]["location"]["gps"]
            rows = sentences("\r\n".join(gps.get("nmea") or []).encode())
            out.append({**entry, **summarise(rows), "silent": not rows})
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
    return out


def check() -> dict:
    if serial is None:
        return {"ok": False, "error": "pyserial not installed"}
    found = []
    with _lock:
        for dev, usb, bauds in _candidates():
            r = _read_receiver(dev, usb, bauds)
            if r:
                found.append(r)
                if dev.startswith("/dev/ttyS"):
                    serial_ports_used.add(os.path.basename(dev))
        if not any(r["kind"] == "modem" for r in found):
            found += _modem_gps()
    if not found:
        return {"ok": False, "error": "No GPS receiver found"}
    return {"ok": any(not r.get("silent") for r in found), "receivers": found, "error": "The GPS in the modem did not answer."}


def find_internal():
    """At start-up: learn which built-in serial ports are a GPS, so they are not offered as sockets."""
    if serial is None:
        return
    with _lock:
        for dev, usb, bauds in _candidates(internal_only=True):
            for baud in bauds:
                try:
                    with _open(dev, baud) as port:
                        if sentences(_listen(port, 1.6, lambda r: sentences(r))):
                            serial_ports_used.add(os.path.basename(dev))
                            break
                except (OSError, serial.SerialException):
                    break
