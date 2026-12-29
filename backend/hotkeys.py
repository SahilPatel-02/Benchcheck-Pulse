"""Ctrl+Alt+C: switch between the dashboard and the troubleshooting console.

The keys are read from the kernel instead of the web page, so the shortcut also works when the
dashboard is frozen, still black, or has lost the keyboard: that is when the console is needed.
While the keyboard test is open it holds every key, so the shortcut rests until the test closes.
"""
import select
import subprocess
import threading
import time

from .probes import input_events
from .util import read

RESCAN_S = 3  # docked and USB keyboards can appear at any time


def is_console_shortcut(pressed: set, ecodes) -> bool:
    ctrl = {ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL}
    alt = {ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT}
    return ecodes.KEY_C in pressed and bool(pressed & ctrl) and bool(pressed & alt)


def toggle_console():
    """Dashboard (tty1) -> console (tty2), and back again."""
    target = "1" if read("/sys/class/tty/tty0/active", "") == "tty2" else "2"
    return subprocess.run(["chvt", target], capture_output=True).returncode == 0


def _watch(evdev, ecodes):
    devices, scanned = {}, 0.0
    while True:
        if time.monotonic() - scanned > RESCAN_S:
            scanned = time.monotonic()
            for path in evdev.list_devices():
                if path in devices:
                    continue
                try:
                    d = evdev.InputDevice(path)
                    if input_events.classify(d) == "keyboard":
                        devices[path] = d
                    else:
                        d.close()
                except OSError:
                    pass
        if not devices:
            time.sleep(1)
            continue
        ready, _, _ = select.select(list(devices.values()), [], [], 1)
        for d in ready:
            try:
                for ev in d.read():
                    if ev.type == ecodes.EV_KEY and ev.code == ecodes.KEY_C and ev.value == 1 \
                            and is_console_shortcut(set(d.active_keys()) | {ecodes.KEY_C}, ecodes):
                        toggle_console()
            except OSError:  # unplugged
                devices.pop(d.path, None)
                d.close()


def _forever():
    while True:
        try:
            _watch(input_events.evdev, input_events.ecodes)
        except Exception as e:  # keep the way out of trouble working
            print(f"shortcut watcher restarted: {e}", flush=True)
            time.sleep(2)


def start():
    if input_events.evdev is not None:
        threading.Thread(target=_forever, daemon=True).start()
