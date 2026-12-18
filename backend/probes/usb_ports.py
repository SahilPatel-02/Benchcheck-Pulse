"""USB port test: records every USB device plugged in after the test starts.

Polls /sys/bus/usb/devices once a second. Devices already present at startup
(internal camera, Bluetooth, touch controller, card reader) form the baseline,
so the list shows only what the tech plugs in.
"""
import re
import threading
import time

from ..util import listdir, read

DEV_RE = re.compile(r"^\d+-[\d.]+$")
SPEED = {"1.5": "USB 1.0 low", "12": "USB 1.1", "480": "USB 2.0", "5000": "USB 3.x 5 Gbps",
         "10000": "USB 3.x 10 Gbps", "20000": "USB 3.2 20 Gbps"}


def snapshot():
    devs = {}
    for name in listdir("/sys/bus/usb/devices"):
        if not DEV_RE.match(name):
            continue
        base = f"/sys/bus/usb/devices/{name}"
        speed = read(f"{base}/speed", "")
        devs[name] = {
            "port": name,
            "vid_pid": f"{read(f'{base}/idVendor', '')}:{read(f'{base}/idProduct', '')}",
            "product": read(f"{base}/product", "") or "",
            "manufacturer": read(f"{base}/manufacturer", "") or "",
            "speed": SPEED.get(speed, f"{speed} Mbps" if speed else ""),
            "hub": read(f"{base}/bDeviceClass", "") == "09",
        }
    return devs


class Tracker:
    def __init__(self):
        self.lock = threading.Lock()
        self.baseline = set(snapshot())
        self.present = {}
        self.seen = []
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            cur = snapshot()
            with self.lock:
                for k, v in cur.items():
                    if k not in self.baseline and k not in self.present and not v["hub"]:
                        self.seen.append({**v, "time": time.strftime("%H:%M:%S")})
                self.present = {k: v for k, v in cur.items() if k not in self.baseline}
            time.sleep(1)

    def state(self):
        with self.lock:
            ports = sorted({s["port"] for s in self.seen})
            return {"present": list(self.present.values()), "seen": list(self.seen), "ports_tested": ports}

    def reset(self):
        with self.lock:
            self.baseline = set(snapshot()) - set(self.present)
            self.seen = []
