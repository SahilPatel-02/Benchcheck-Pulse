"""Wi-Fi, Bluetooth, WWAN (LTE) and wired network checks."""
import json
import os
import re
import time

from ..util import exists, listdir, p, read, read_int, run


def rfkill():
    out = []
    for r in listdir("/sys/class/rfkill"):
        base = f"/sys/class/rfkill/{r}"
        out.append({"id": r, "type": read(f"{base}/type", ""), "name": read(f"{base}/name", ""),
                    "soft_blocked": read(f"{base}/soft") == "1", "hard_blocked": read(f"{base}/hard") == "1"})
    return out


# A mobile data modem also shows up as a "network card" and can claim a link with no cable at all.
MODEM_DRIVERS = {"cdc_mbim", "qmi_wwan", "huawei_cdc_ncm", "sierra_net", "cdc_ether", "cdc_ncm", "rndis_host", "ipheth",
                 "mtk_t7xx", "iosm", "mhi_net", "thunderbolt-net"}
# These two drivers also run ordinary USB network adapters. Only the maker tells an adapter from a modem.
ADAPTER_DRIVERS = {"cdc_ether", "cdc_ncm"}
ADAPTER_MAKERS = {"0b95", "0bda", "17ef", "413c", "03f0", "2357", "13b1", "050d", "0424", "045e", "04da", "20f4"}
_chip_names = {}


def _link_name(path):
    try:
        return os.path.basename(os.readlink(p(path)))
    except OSError:
        return ""


def _is_wifi(n):
    base = f"/sys/class/net/{n}"
    return exists(f"{base}/wireless") or exists(f"{base}/phy80211") or "DEVTYPE=wlan" in (read(f"{base}/uevent", "") or "")


def _chip_name(n):
    if n not in _chip_names:
        _, out, _ = run(["udevadm", "info", "-q", "property", "-p", f"/sys/class/net/{n}"], timeout=5)
        props = dict(l.split("=", 1) for l in (out or "").splitlines() if "=" in l)
        maker = re.split(r" (?:Corp|Co\.|Semi|Inc|Ltd)", props.get("ID_VENDOR_FROM_DATABASE", ""))[0]
        name = f"{maker} {props.get('ID_MODEL_FROM_DATABASE', '')}".strip()
        if name:  # may not be known yet right after the adapter was plugged in
            _chip_names[n] = name
        return name
    return _chip_names[n]


def _is_modem(base, driver):
    if driver in ADAPTER_DRIVERS and (read(f"{base}/device/../idVendor", "") or "").lower() in ADAPTER_MAKERS:
        return False
    return driver in MODEM_DRIVERS


def ethernet():
    """Real network sockets, the chip behind each, and whether a cable link is up."""
    out = []
    for n in listdir("/sys/class/net"):
        base = f"/sys/class/net/{n}"
        driver = _link_name(f"{base}/device/driver")
        if (not exists(f"{base}/device") or _is_wifi(n) or n.startswith("ww") or _is_modem(base, driver)
                or "DEVTYPE=" in (read(f"{base}/uevent", "") or "") or read(f"{base}/type", "1") != "1"):
            continue
        if not int(read(f"{base}/flags", "0x0") or "0x0", 16) & 1:  # not switched on yet
            run(["ip", "link", "set", n, "up"])
        speed = read_int(f"{base}/speed", 0) or 0
        # Both must agree: some drivers report a link before they know it.
        link = read(f"{base}/carrier") == "1" and speed > 0
        out.append({"name": n, "link": link, "speed_mbps": speed if link else None, "chip": _chip_name(n),
                    "usb": _link_name(f"{base}/device/subsystem") == "usb", "mac": read(f"{base}/address", "")})
    out.sort(key=lambda e: e["usb"])  # the unit's own socket first
    return {"ok": any(e["link"] for e in out), "ports": out}


def wifi_interfaces():
    return [n for n in listdir("/sys/class/net") if _is_wifi(n)]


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
