"""Wi-Fi, Bluetooth, WWAN (LTE) and GPS checks."""
import glob
import json
import re
import time

from ..util import exists, listdir, read, run

try:
    import serial  # pyserial
except ImportError:
    serial = None


def rfkill():
    out = []
    for r in listdir("/sys/class/rfkill"):
        base = f"/sys/class/rfkill/{r}"
        out.append({"id": r, "type": read(f"{base}/type", ""), "name": read(f"{base}/name", ""),
                    "soft_blocked": read(f"{base}/soft") == "1", "hard_blocked": read(f"{base}/hard") == "1"})
    return out


def ethernet():
    """Wired ports and whether a cable link is up (plug a live network cable in to test)."""
    out = []
    for n in listdir("/sys/class/net"):
        if not exists(f"/sys/class/net/{n}/device") or exists(f"/sys/class/net/{n}/wireless"):
            continue
        run(["ip", "link", "set", n, "up"])
        out.append({"name": n, "link": read(f"/sys/class/net/{n}/carrier") == "1",
                    "speed_mbps": read(f"/sys/class/net/{n}/speed"), "mac": read(f"/sys/class/net/{n}/address", "")})
    return {"ok": any(e["link"] for e in out), "ports": out}


def wifi_interfaces():
    return [n for n in listdir("/sys/class/net") if exists(f"/sys/class/net/{n}/wireless")]


def parse_iw_scan(text: str):
    nets, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("BSS "):
            cur = {"ssid": "", "signal": None}
            nets.append(cur)
        elif cur is not None and line.startswith("signal:"):
            m = re.search(r"(-?\d+(\.\d+)?)", line)
            cur["signal"] = float(m.group(1)) if m else None
        elif cur is not None and line.startswith("SSID:"):
            cur["ssid"] = line[5:].strip() or "(hidden)"
    nets.sort(key=lambda n: n["signal"] if n["signal"] is not None else -999, reverse=True)
    return nets


def wifi_scan():
    run(["rfkill", "unblock", "wifi"])
    ifaces = wifi_interfaces()
    if not ifaces:
        return {"ok": False, "error": "No Wi-Fi adapter detected"}
    iface = ifaces[0]
    run(["ip", "link", "set", iface, "up"])
    rc, out, err = None, "", ""
    for _ in range(3):  # a freshly powered adapter often answers "busy" once
        rc, out, err = run(["iw", "dev", iface, "scan"], timeout=25)
        if rc == 0:
            break
        time.sleep(2)
    nets = parse_iw_scan(out or "")
    return {"ok": rc == 0 and len(nets) > 0, "interface": iface,
            "driver": (read(f"/sys/class/net/{iface}/device/uevent", "") or "").split("DRIVER=")[-1].split("\n")[0],
            "count": len(nets), "networks": nets[:15], "error": "" if rc == 0 else err.strip()}


def bluetooth_scan():
    run(["rfkill", "unblock", "bluetooth"])
    adapters = [a for a in listdir("/sys/class/bluetooth") if re.match(r"^hci\d+$", a)]
    if not adapters:
        return {"ok": False, "error": "No Bluetooth adapter detected"}
    run(["bluetoothctl", "power", "on"], timeout=10)
    _, out, _ = run(["bluetoothctl", "--timeout", "10", "scan", "on"], timeout=20)
    _, devs, _ = run(["bluetoothctl", "devices"], timeout=10)
    found = {}
    for line in (out or "").splitlines() + (devs or "").splitlines():
        m = re.search(r"Device ((?:[0-9A-F]{2}:){5}[0-9A-F]{2}) ?(.*)", line)
        if m:
            found[m.group(1)] = m.group(2).strip()
    return {"ok": True, "adapter": adapters[0], "count": len(found),
            "devices": [{"addr": k, "name": v} for k, v in list(found.items())[:20]]}


def wwan():
    rc, out, err = run(["mmcli", "-L", "-J"], timeout=15)
    if rc is None:
        return {"ok": False, "error": err}
    try:
        paths = json.loads(out).get("modem-list", [])
    except json.JSONDecodeError:
        paths = []
    if not paths:
        return {"ok": False, "error": "No LTE/WWAN modem detected (it can take up to 30 s after boot)"}
    modems = []
    for path in paths:
        _, mo, _ = run(["mmcli", "-m", path, "-J"], timeout=15)
        try:
            m = json.loads(mo)["modem"]
        except (json.JSONDecodeError, KeyError):
            continue
        g, s = m.get("generic", {}), m.get("3gpp", {})
        modems.append({
            "manufacturer": g.get("manufacturer", ""), "model": g.get("model", ""),
            "firmware": g.get("revision", ""), "imei": s.get("imei", "") or g.get("equipment-identifier", ""),
            "state": g.get("state", ""), "sim": g.get("sim", "--") != "--",
            "signal_pct": (g.get("signal-quality") or {}).get("value"),
            "operator": s.get("operator-name", ""),
        })
    return {"ok": bool(modems), "modems": modems}


def _nmea_summary(lines):
    fix, sats = False, 0
    for l in lines:
        f = l.split(",")
        if l[3:6] == "GGA" and len(f) > 7:
            fix = fix or (f[6] not in ("", "0"))
            sats = max(sats, int(f[7]) if f[7].isdigit() else 0)
        if l[3:6] == "GSV" and len(f) > 3 and f[3].isdigit():
            sats = max(sats, int(f[3]))
    return fix, sats


def gps():
    """Looks for NMEA sentences on serial/USB ports (dedicated GPS or the modem's GPS port)."""
    if serial is None:
        return {"ok": False, "error": "pyserial not installed"}
    ports = sorted(set(glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyS[0-9]")))
    deadline = time.time() + 30
    for port in ports:
        for baud in (9600, 4800):
            if time.time() > deadline:
                break
            try:
                with serial.Serial(port, baud, timeout=0.5) as s:
                    lines, end = [], time.time() + 2.5
                    while time.time() < end:
                        l = s.readline().decode("ascii", "ignore").strip()
                        if l.startswith("$G") or l.startswith("$B"):
                            lines.append(l)
                    if lines:
                        fix, sats = _nmea_summary(lines)
                        return {"ok": True, "port": port, "baud": baud, "fix": fix, "satellites": sats,
                                "sample": lines[:5],
                                "note": "" if fix else "GPS receiver answers. A fix needs sky view, usually by a window or outside."}
            except (OSError, serial.SerialException):
                break
    return {"ok": False, "error": "No GPS data found on serial/USB ports", "ports_checked": ports}
