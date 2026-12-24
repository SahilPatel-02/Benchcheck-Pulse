"""Every connector a technician can reach on the unit, and whether it has been seen working.

USB sockets come from the kernel's port list. The firmware marks each port as
"hotplug" (a socket on the outside), "hardwired" (the camera, Bluetooth, touch
controller and so on) or "not used", so internal devices are left out. A USB 3
socket shows up twice (its USB 2 half and its USB 3 half); the two are joined.
Other connectors come from the graphics, network, sound and card-reader drivers.
"""
import os
import re
import threading
import time

from ..util import exists, listdir, p, read, read_int, run
from . import gps, radios
from .usb_ports import SPEED

ROOT_HUB_RE = re.compile(r"^usb(\d+)$")


def _link(path: str) -> str:
    try:
        return os.path.basename(os.readlink(p(path)))
    except OSError:
        return ""


_built_in = set()   # ports whose device was there from the start and is part of the unit
_looked = False


def _is_built_in(path: str) -> bool:
    """A camera, Bluetooth, smart card reader or modem: never something a technician plugs in to test."""
    for d in listdir(path):
        if not re.match(r"^\d+-[\d.]+:\d", d):
            continue
        cls = "".join(read(f"{path}/{d}/{f}", "") or "" for f in ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol"))
        if cls[:2] in ("0e", "0b") or cls == "e00101" or _link(f"{path}/{d}/driver") in ("cdc_mbim", "qmi_wwan", "sierra_net"):
            return True
    return False


def _note_built_in(raw: dict):
    """Some BIOSes mark internal ports as outside sockets. What is in them just after start-up gives them away."""
    global _looked
    uptime = float((read("/proc/uptime", "") or "9999").split()[0])
    if not _looked or uptime < 180:
        _built_in.update(n for n, r in raw.items() if r["device"] and _is_built_in(r["path"]))
    _looked = True


def usb_sockets() -> tuple:
    """([{id, type_c, usb3, device}], uncertain). `device` is what is plugged in now, or None."""
    raw = {}
    for root in listdir("/sys/bus/usb/devices"):
        m = ROOT_HUB_RE.match(root)
        if not m:
            continue
        bus = m.group(1)
        hub_speed = read_int(f"/sys/bus/usb/devices/{root}/speed", 0) or 0
        hub = f"/sys/bus/usb/devices/{bus}-0:1.0"
        for name in listdir(hub):
            if not re.match(rf"^usb{bus}-port\d+$", name):
                continue
            base = f"{hub}/{name}"
            raw[name] = {"connect_type": read(f"{base}/connect_type", "unknown"), "peer": _link(f"{base}/peer"),
                         "type_c": exists(f"{base}/connector"), "usb3": hub_speed >= 5000,
                         "device": _device(f"{base}/device"), "path": f"{base}/device"}
    _note_built_in(raw)
    wanted = {n for n, r in raw.items() if r["connect_type"] == "hotplug"}
    uncertain = not wanted
    if uncertain:  # the firmware says nothing: show every port it does not call internal
        wanted = {n for n, r in raw.items() if r["connect_type"] == "unknown"}
    sockets, done = [], set()
    for name in sorted(wanted, key=lambda n: [int(x) for x in re.findall(r"\d+", n)]):
        if name in done:
            continue
        halves = [name] + ([raw[name]["peer"]] if raw[name]["peer"] in raw else [])
        done.update(halves)
        if _built_in.intersection(halves):
            continue
        sockets.append({"id": "usb:" + "+".join(sorted(halves)),
                        "type_c": any(raw[h]["type_c"] for h in halves),
                        "usb3": any(raw[h]["usb3"] for h in halves),
                        "device": next((raw[h]["device"] for h in halves if raw[h]["device"]), None)})
    return sockets, uncertain


def _device(path: str):
    if not exists(f"{path}/idVendor"):
        return None
    speed = read(f"{path}/speed", "")
    return {"name": (read(f"{path}/product", "") or "USB device").strip(),
            "speed": SPEED.get(speed, f"{speed} Mbps" if speed else "")}


def video_outputs(has_type_c: bool) -> list:
    names = {"HDMI": "HDMI", "VGA": "VGA", "DVI": "DVI", "DP": "DisplayPort"}
    found = {}
    for d in listdir("/sys/class/drm"):
        m = re.match(r"^card\d+-(HDMI|VGA|DVI|DP)(?:-[A-Z])?-\d+$", d)
        if not m:
            continue
        kind = m.group(1)
        connected = read(f"/sys/class/drm/{d}/status") == "connected"
        # On units with USB-C, "DisplayPort" outputs are usually inside the USB-C socket or a dock.
        if kind == "DP" and has_type_c and not connected:
            continue
        found.setdefault(kind, []).append(connected)
    out = []
    for kind, states in found.items():
        # HDMI and DisplayPort drivers often expose spare outputs; one socket per kind is normal.
        out.append({"id": f"video:{kind}", "kind": "video", "name": names[kind], "now": any(states),
                    "detail": "Monitor connected" if any(states) else "Connect a monitor or TV"})
    return out


def headphone_jacks() -> list:
    """Jack sensing from the sound chip: [True/False plugged] or [] when there is no jack."""
    _, cards, _ = run(["aplay", "-l"], timeout=5)
    for n in sorted(set(re.findall(r"^card (\d+):", cards or "", re.M))):
        _, out, _ = run(["amixer", "-c", n, "contents"], timeout=5)
        states = []
        for block in re.split(r"^numid=", out or "", flags=re.M):
            if re.search(r"name='(Headphone|Headset)[^']*Jack'", block):
                m = re.search(r": values=(on|off)", block)
                states.append(bool(m and m.group(1) == "on"))
        if states:
            return [any(states)]
    return []


def card_reader() -> list:
    """[card inserted] if the unit has a memory card reader, else []."""
    hosts = []
    for h in listdir("/sys/class/mmc_host"):
        cards = [c for c in listdir(f"/sys/class/mmc_host/{h}") if c.startswith(h + ":")]
        types = {read(f"/sys/class/mmc_host/{h}/{c}/type", "") for c in cards}
        if "MMC" in types or "SDIO" in types:  # soldered eMMC storage or a Wi-Fi chip, not a slot
            continue
        hosts.append("SD" in types)
    if hosts:
        return [any(hosts)]
    for d in listdir("/sys/bus/usb/devices"):  # readers that are wired inside as USB devices
        if re.search(r"card ?reader|SD/MMC", read(f"/sys/bus/usb/devices/{d}/product", "") or "", re.I):
            return [False]
    return []


def smart_card_reader() -> bool:
    return any(read(f"/sys/bus/usb/devices/{d}/bInterfaceClass") == "0b" for d in listdir("/sys/bus/usb/devices"))


def serial_ports() -> list:
    """Real 9-pin sockets. Leaves out the processor's internal serial lines, Intel's remote management
    port, and a serial port that the built-in GPS is wired to."""
    out = []
    for n in listdir("/sys/class/tty"):
        if not re.match(r"^ttyS\d+$", n) or (read_int(f"/sys/class/tty/{n}/type", 0) or 0) == 0 or n in gps.serial_ports_used:
            continue
        where = os.path.realpath(p(f"/sys/class/tty/{n}"))
        pci = re.findall(r"/(\w{4}:\w\w:\w\w\.\w)/", where)
        if "/pnp" in where or (pci and read(f"/sys/bus/pci/devices/{pci[-1]}/vendor") != "0x8086"):
            out.append(n)
    return sorted(out, key=lambda n: int(n[4:]))


def collect() -> dict:
    sockets, uncertain = usb_sockets()
    ports = []
    counts = {}
    for s in sockets:
        label = "USB-C" if s["type_c"] else "USB"
        counts[label] = counts.get(label, 0) + 1
        dev = s["device"]
        speed_hint = "USB 3 (fast)" if s["usb3"] else "USB 2"
        ports.append({"id": s["id"], "kind": "usbc" if s["type_c"] else "usb", "name": f"{label} port {counts[label]}",
                      "now": bool(dev), "detail": f"{dev['name']} · {dev['speed']}" if dev else f"{speed_hint}: plug a USB stick in"})
    has_type_c = any(s["type_c"] for s in sockets)
    if not has_type_c:  # the USB-C sockets are known but not tied to a USB port
        for i, name in enumerate(n for n in listdir("/sys/class/typec") if re.match(r"^port\d+$", n)):
            has_type_c = True
            partner = exists(f"/sys/class/typec/{name}-partner")
            ports.append({"id": f"typec:{name}", "kind": "usbc", "name": f"USB-C port {i + 1}", "now": partner,
                          "detail": "Something is connected" if partner else "Plug a USB-C device in"})
    counts = {False: 0, True: 0}
    for e in radios.ethernet()["ports"]:
        counts[e["usb"]] += 1
        name = "Ethernet (dock or USB adapter)" if e["usb"] else "Ethernet"
        name += f" {counts[e['usb']]}" if counts[e["usb"]] > 1 else ""
        state = f"Cable link at {e['speed_mbps']} Mb/s" if e["link"] else "No cable link. Plug in a live network cable"
        ports.append({"id": f"eth:{e['name']}", "kind": "ethernet", "name": name, "now": e["link"],
                      "detail": state + (f" · {e['chip']}" if e["chip"] else "")})
    ports.extend(video_outputs(has_type_c))
    for present in card_reader():
        ports.append({"id": "sd", "kind": "sd", "name": "Memory card reader", "now": present,
                      "detail": "Card detected" if present else "Insert an SD card"})
    for plugged in headphone_jacks():
        ports.append({"id": "jack", "kind": "jack", "name": "Headphone jack", "now": plugged,
                      "detail": "Headphones detected" if plugged else "Plug headphones in"})
    if smart_card_reader():
        ports.append({"id": "smartcard", "kind": "smartcard", "name": "Smart card reader", "now": False, "manual": True,
                      "detail": "Check by hand, then tap to mark it OK"})
    for i, name in enumerate(serial_ports()):
        ports.append({"id": f"serial:{name}", "kind": "serial", "name": f"Serial port {i + 1}", "now": False, "manual": True,
                      "detail": "Check by hand, then tap to mark it OK"})
    return {"ports": ports, "uncertain": uncertain}


class Tracker:
    """Remembers which ports have worked, even after the test plug is taken out again."""

    def __init__(self, interval: float = 1.0):
        self.lock = threading.Lock()
        self.worked = {}
        self.interval = interval
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                sockets, _ = usb_sockets()  # cheap; catches a stick that is in for only a moment
                with self.lock:
                    for s in sockets:
                        if s["device"]:
                            self.worked[s["id"]] = f"{s['device']['name']} · {s['device']['speed']}"
            except Exception:  # never let the watcher die
                pass
            time.sleep(self.interval)

    def state(self) -> dict:
        data = collect()
        with self.lock:
            for port in data["ports"]:
                if port["now"]:
                    self.worked[port["id"]] = port["detail"]
                port["ok"] = port["id"] in self.worked
                if port["ok"] and not port["now"]:
                    port["detail"] = "Worked: " + self.worked[port["id"]]
        return data

    def reset(self):
        with self.lock:
            self.worked = {}
