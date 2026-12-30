"""Every connector a technician can reach on the unit, and whether it has been seen working.

USB sockets come from the kernel's port list. The firmware marks each port as
"hotplug" (a socket on the outside), "hardwired" (the camera, Bluetooth, touch
controller and so on) or "not used", so internal devices are left out. That list
is still too long on many units:
  - a USB 3 socket shows up twice (its USB 2 half and its USB 3 half);
  - a USB-C socket shows up as a USB-C connector and again as plain USB ports,
    often without any note that they belong together.
So the halves are joined where the kernel knows, USB-C sockets are taken off the
number of plain ones, and the Tracker learns the rest by watching what appears at
the same moment. The number of plain USB sockets stays an estimate: a technician
can correct it, and the correction is kept for that model (see Settings).
The BIOS can also be wrong the other way: a real socket marked as internal, or sockets
wired through a hub inside the unit (docks and keyboard bases). A device that is plugged
in anywhere while Pulse is running proves that there is a socket there (see other_places).
Other connectors come from the graphics, network, sound and card-reader drivers.
"""
import json
import os
import re
import threading
import time

from ..util import exists, listdir, p, read, read_int, run
from . import gps, radios

SPEED = {"1.5": "USB 1.0 low", "12": "USB 1.1", "480": "USB 2.0", "5000": "USB 3.x 5 Gbps",
         "10000": "USB 3.x 10 Gbps", "20000": "USB 3.2 20 Gbps"}

ROOT_HUB_RE = re.compile(r"^usb(\d+)$")


def _link(path: str) -> str:
    try:
        return os.path.basename(os.readlink(p(path)))
    except OSError:
        return ""


# Makers of fingerprint readers, keyboard light controllers, touch panels (056a) and GPS chips (1546): inside the unit
INTERNAL_MAKERS = {"056a", "1546", "06cb", "138a", "27c6", "1c7a", "10a5", "147e", "08ff", "048d"}

_built_in = set()   # ports whose device was there from the start and is part of the unit
_looked = False


CARD_READER_RE = re.compile(r"card ?reader|SD/MMC|\bCRW\b", re.I)


def _is_touch_screen(interface: str) -> bool:
    for hid in listdir(interface):
        for n in listdir(f"{interface}/{hid}/input"):
            props = read(f"{interface}/{hid}/input/{n}/properties", "0") or "0"
            if int(props.split()[-1], 16) & 2:        # INPUT_PROP_DIRECT: you touch the picture itself
                return True
    return False


def _is_built_in(path: str) -> bool:
    """A camera, Bluetooth, fingerprint reader, touch screen, modem and so on: never something a technician plugs in to test."""
    if (read(f"{path}/idVendor", "") or "").lower() in INTERNAL_MAKERS or CARD_READER_RE.search(read(f"{path}/product", "") or ""):
        return True
    for d in listdir(path):
        if not re.match(r"^\d+-[\d.]+:\d", d):
            continue
        cls = "".join(read(f"{path}/{d}/{f}", "") or "" for f in ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol"))
        if cls[:2] in ("0e", "0b") or cls == "e00101" or _link(f"{path}/{d}/driver") in ("cdc_mbim", "qmi_wwan", "sierra_net"):
            return True
        if _is_touch_screen(f"{path}/{d}"):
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
    """([{id, main, usb3, typec, device}], uncertain).

    main    the socket has a USB 2 half. Every real socket has one, so a USB 3 half on its own
            belongs to a socket that is already in the list.
    typec   the USB-C connector ("port0") it belongs to, if the firmware says so
    device  what is plugged in now, or None
    """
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
                         "typec": _link(f"{base}/connector"), "usb3": hub_speed >= 5000,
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
                        "main": any(not raw[h]["usb3"] for h in halves),
                        "usb3": any(raw[h]["usb3"] for h in halves),
                        "typec": next((raw[h]["typec"] for h in halves if raw[h]["typec"]), ""),
                        "device": next((raw[h]["device"] for h in halves if raw[h]["device"]), None)})
    return sockets, uncertain


def _interfaces(path: str) -> list:
    """Class, subclass and protocol of each function, such as "080650" for a USB stick."""
    return ["".join(read(f"{path}/{d}/{f}", "") or "" for f in ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol"))
            for d in listdir(path) if re.match(r"^\d+-[\d.]+:\d", d)]


def other_places(sockets: list) -> list:
    """Devices that are plugged in where the BIOS lists no socket. Same form as usb_sockets(), and also:

    storage  it is a USB stick or drive
    behind   ids of the places, nearest last, of the hubs it is connected through
    """
    root = "/sys/bus/usb/devices"
    listed = {half: s["id"] for s in sockets for half in s["id"][4:].split("+")}
    names = [d for d in listdir(root) if re.match(r"^\d+-[\d.]+$", d)]

    def place(name):
        """The id of the socket that the device `name` ("3-2" or "3-2.1") is in."""
        if "." in name:
            hub, n = name.rsplit(".", 1)
            port, folder = f"{hub}-port{n}", f"{root}/{hub}/{hub}:1.0"
        else:
            bus, n = name.split("-")
            port, folder = f"usb{bus}-port{n}", f"{root}/{bus}-0:1.0"
        if port in listed:
            return listed[port], folder, port
        return "usb:" + "+".join(sorted(filter(None, {port, _link(f"{folder}/{port}/peer")}))), folder, port

    out = {}
    for name in names:
        path = f"{root}/{name}"
        sid, folder, port = place(name)
        if port in listed or not exists(f"{path}/idVendor") or _is_built_in(path):
            continue
        parts = name.split(".")
        out[sid] = {"id": sid, "main": (read_int(f"{path}/speed", 0) or 0) < 5000, "usb3": (read_int(f"{path}/speed", 0) or 0) >= 5000,
                    "typec": _link(f"{folder}/{port}/connector"), "device": _device(path), "extra": True,
                    "storage": any(c.startswith("08") for c in _interfaces(path)),
                    "behind": [place(".".join(parts[:i]))[0] for i in range(1, len(parts))]}
    return list(out.values())


def typec_ports() -> dict:
    """{"port0": {"partner": something is plugged in, "charging": power comes in through it}}"""
    out = {}
    for n in listdir("/sys/class/typec"):
        if re.match(r"^port\d+$", n):
            partner = exists(f"/sys/class/typec/{n}-partner")
            out[n] = {"partner": partner, "charging": partner and "[sink]" in (read(f"/sys/class/typec/{n}/power_role", "") or "")}
    return out


def _device(path: str):
    if not exists(f"{path}/idVendor"):
        return None
    speed = read(f"{path}/speed", "")
    return {"name": (read(f"{path}/product", "") or "USB device").strip(),
            "speed": SPEED.get(speed, f"{speed} Mbps" if speed else ""), "maker": read(f"{path}/idVendor", ""),
            "hub": read(f"{path}/bDeviceClass", "") == "09"}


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
            name = re.search(r"name='((?:Headphone|Headset)[^']*Jack)'", block)
            if name and "Phantom" not in name.group(1):      # a "phantom" jack has no sensor and always says plugged in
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
        if CARD_READER_RE.search(read(f"/sys/bus/usb/devices/{d}/product", "") or ""):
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


def dead_network_chips() -> list:
    """Wired network chips that are fitted but gave no network socket: no Linux driver, or the chip did not start."""
    out = []
    for d in listdir("/sys/bus/pci/devices"):
        base = f"/sys/bus/pci/devices/{d}"
        if (read(f"{base}/class", "") or "").startswith("0x0200") and not listdir(f"{base}/net"):
            out.append(d)
    return out


def other_ports(has_type_c: bool) -> list:
    """Everything that is not a USB socket."""
    ports = []
    counts = {False: 0, True: 0}
    for e in radios.ethernet()["ports"]:
        counts[e["usb"]] += 1
        name = "Ethernet (dock or USB adapter)" if e["usb"] else "Ethernet"
        name += f" {counts[e['usb']]}" if counts[e["usb"]] > 1 else ""
        state = f"Cable link at {e['speed_mbps']} Mb/s" if e["link"] else "No cable link. Plug in a live network cable"
        ports.append({"id": f"eth:{e['name']}", "kind": "ethernet", "name": name, "now": e["link"],
                      "detail": state + (f" · {e['chip']}" if e["chip"] else "")})
    for d in dead_network_chips():
        ports.append({"id": f"eth:{d}", "kind": "ethernet", "name": "Ethernet", "now": False, "manual": True,
                      "detail": "The network chip is there, but Pulse cannot use it. Test it in Windows, then tap"})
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
    return ports


class Settings:
    """Corrections a technician made for this model: the number of USB sockets, and ports it does not have.

    `folder` returns the directory to keep them in. It is asked for on first use, because the pen drive
    may not be ready when Pulse starts.
    """

    def __init__(self, folder=None, model: str = ""):
        self.folder, self.model, self._all = folder, model, None

    def _file(self):
        return os.path.join(self.folder(), "port-settings.json") if self.folder else None

    def get(self) -> dict:
        if self._all is None:
            try:
                with open(self._file() or "", encoding="utf-8") as f:
                    self._all = json.load(f)
            except (OSError, ValueError):
                self._all = {}
            if not isinstance(self._all, dict):
                self._all = {}
        mine = self._all.get(self.model)
        return mine if isinstance(mine, dict) else {}

    def change(self, **values):
        self._all[self.model] = {**self.get(), **values}
        path = self._file()
        if path:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(self._all, f, indent=1)
            except OSError:
                pass            # still used until the unit is switched off


START_UP_S = 60         # built-in devices can take this long to show up after the unit is switched on
REPLUG_S = 2.5          # out for at least this long counts as unplugged by hand
TOGETHER_S = 3.0        # a USB-C plug and its USB device show up within this time of each other


class Tracker:
    """Watches the ports: which have worked (also after the plug is out again), and which belong together."""

    def __init__(self, interval: float = 1.0, settings: Settings = None):
        self.lock = threading.RLock()
        self.interval = interval
        self.settings = settings or Settings()
        self.reset()
        if interval:
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                self.poll()                # catches a stick that is in for only a moment
            except Exception:  # never let the watcher die
                pass
            time.sleep(self.interval)

    def reset(self):
        with self.lock:
            self.worked = {}               # port id -> what was seen working there, in the order it was seen
            self.links = {}                # USB socket id -> USB-C connector, learned
            self.same = {}                 # lone USB 3 half -> the socket it belongs to, learned
            self.since = {}                # what is plugged in now -> when it appeared (None: before we looked)
            self.gone = {}                 # what was taken out -> (when, its "since")
            self.first = True
            self.unproven = []             # names of devices that were there from the start in a place that may be internal
            self.jack = {"was_out": False, "in": 0}

    # ---- USB ----
    def poll(self, now: float = None):
        now = time.monotonic() if now is None else now
        sockets, uncertain = usb_sockets()
        typec = typec_ports()
        others = other_places(sockets)
        starting = self.first or float((read("/proc/uptime", "") or "9999").split()[0]) < START_UP_S
        with self.lock:
            here = {s["id"] for s in sockets + others if s["device"]} | {n for n, t in typec.items() if t["partner"]}
            for k in [k for k in self.since if k not in here]:
                self.gone[k] = (now, self.since.pop(k))
            for k in here - set(self.since):
                left, was = self.gone.get(k, (None, None))
                # A built-in device that restarts itself is back at once. That is not somebody plugging it in.
                blip = left is not None and was is None and now - left < REPLUG_S
                self.since[k] = None if starting or blip else now
            sockets = sockets + self._proven(others)
            self._learn(sockets, typec)
            self.first = False
            for s in sockets:
                if s["device"] and s["device"]["hub"] and self.since.get(s["id"]) is None:
                    continue                   # a hub that was there from the start may be part of the unit
                if s["device"]:
                    self.worked[s["id"]] = f"{s['device']['name']} · {s['device']['speed']}"
            for n, t in typec.items():
                if t["charging"]:
                    self.worked[n + ":power"] = "Charging works"
                elif t["partner"]:
                    self.worked.setdefault(n, "Something was connected")
        return sockets, typec, uncertain

    def _proven(self, others):
        """The devices in unlisted places that are certainly in a socket: plugged in while we watched, or a USB stick."""
        self.unproven, out = [], []
        for o in others:
            if any(self.since.get(hub) is not None for hub in o["behind"]):
                continue                       # on a hub or dock that was plugged in: that is one socket, already counted
            if self.since.get(o["id"]) is not None or o["id"] in self.worked or o["storage"]:
                out.append(o)
            elif not o["device"]["hub"]:
                self.unproven.append(o["device"]["name"])
        return out

    def _together(self, a, b):
        ta, tb = self.since.get(a), self.since.get(b)
        return ta is not None and tb is not None and abs(ta - tb) <= TOGETHER_S

    def _learn(self, sockets, typec):
        for s in sockets:
            sid = s["id"]
            if s["typec"] or not s["device"]:
                continue
            port = self.links.get(sid)
            if port and not typec.get(port, {}).get("partner"):
                del self.links[sid]        # a device without a plug in that connector: the guess was wrong
            if sid not in self.links:
                near = [n for n, t in typec.items() if t["partner"] and self._together(sid, n)]
                if not near and not s["main"] and self.since.get(sid) is None:
                    # there from the start: a lone USB 3 half is typical for USB-C
                    near = [n for n, t in typec.items() if t["partner"] and not t["charging"]]
                if len(near) == 1:
                    self.links[sid] = near[0]
            if not s["main"] and sid not in self.links:
                # a USB 3 hub or dock appears on both halves of its socket at once
                twin = [o["id"] for o in sockets if o["main"] and o["device"] and o["device"]["maker"] == s["device"]["maker"]
                        and self._together(sid, o["id"])]
                if len(twin) == 1:
                    self.same[sid] = twin[0]

    def _usb(self, sockets, typec, uncertain):
        """(cards, how many plain sockets we expect, the estimate)"""
        link = {s["id"]: s["typec"] or self.links.get(s["id"], "") for s in sockets}
        now = {s["id"]: s["device"] for s in sockets}
        listed = [s for s in sockets if not s.get("extra")]
        plain = [s for s in listed if s["main"] and link[s["id"]] not in typec]
        unplaced = [n for n in typec if not any(s["main"] and link[s["id"]] == n for s in listed)]
        guess = 1 if uncertain else max(0, len(plain) - len(unplaced))
        seen = [i for i in self.worked if i.startswith("usb:") and link.get(i, "") not in typec and i not in self.same]
        want = self.settings.get().get("usb", guess)
        cards = []
        for i in range(max(want, len(seen))):
            card = {"id": f"usb#{i + 1}", "kind": "usb", "name": f"USB port {i + 1}", "now": False, "ok": False, "detail": "Plug a USB stick in"}
            if i < len(seen):
                on = bool(now.get(seen[i]))
                card.update(now=on, ok=True, detail=("" if on else "Worked: ") + self.worked[seen[i]])
            elif i - len(seen) < len(self.unproven):
                card["detail"] = f"{self.unproven[i - len(seen)]} is connected. If it is in a USB port, take it out for 5 seconds and put it back in"
            cards.append(card)
        for i, (n, t) in enumerate(sorted(typec.items(), key=lambda x: int(x[0][4:]))):
            data = [k for k in self.worked if link.get(k) == n]
            on = [k for k in data if now.get(k)]
            power = n + ":power" in self.worked
            if on or data:
                text = ("" if on else "Worked: ") + self.worked[(on or data)[0]] + (" · charging works" if power else "")
            elif power:
                text = ("Charger connected" if t["charging"] else "Worked: charging") + ". Plug a USB-C stick in to test data too"
            elif n in self.worked:
                text = "Something is connected" if t["partner"] else "Worked: something was connected"
            else:
                text = "Plug a USB-C device or charger in"
            cards.append({"id": f"typec:{n}", "kind": "usbc", "name": f"USB-C port {i + 1}", "now": t["partner"],
                          "ok": bool(data or power or n in self.worked), "detail": text})
        return cards, want, guess

    # ---- the rest ----
    def _check_jack(self, port):
        """Some sound chips say "plugged in" just after start-up. Only going from out to in is proof."""
        j = self.jack
        if not port["now"]:
            j.update(was_out=True)
            j["in"] = 0
        elif j["was_out"]:
            j["in"] += 1
            port["now"] = j["in"] >= 2          # two readings in a row, not a blip
            if not port["now"]:
                port["detail"] = "Checking…"
        else:
            port.update(now=False, detail="Says plugged in. Take the plug out and put it back in. If nothing is in it, the sensor may be stuck")

    def state(self) -> dict:
        sockets, typec, uncertain = self.poll()
        others = other_ports(bool(typec) or any(s["typec"] for s in sockets))
        with self.lock:
            cards, want, guess = self._usb(sockets, typec, uncertain)
            for port in others:
                if port["kind"] == "jack":
                    self._check_jack(port)
                if port["now"]:
                    self.worked[port["id"]] = port["detail"]
                port["ok"] = port["id"] in self.worked
                if port["ok"] and not port["now"]:
                    port["detail"] = "Worked: " + self.worked[port["id"]]
            hidden = set(self.settings.get().get("hidden", []))
            ports = cards + others
            return {"ports": [p for p in ports if p["id"] not in hidden], "hidden": sum(p["id"] in hidden for p in ports),
                    "usb_count": want, "usb_corrected": "usb" in self.settings.get(), "usb_guess": guess, "uncertain": uncertain}

    def correct(self, usb=None, hide=None, show_all=False):
        with self.lock:
            now = self.settings.get()
            if usb is not None:
                self.settings.change(usb=max(0, min(12, int(usb))))
            if hide:
                self.settings.change(hidden=sorted({*now.get("hidden", []), str(hide)[:60]}))
            if show_all:
                self.settings.change(hidden=[])
