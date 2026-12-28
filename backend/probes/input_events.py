"""Input device detection and a raw keyboard event stream (Linux evdev).

Keys are read straight from the kernel so that keys a browser never sees
(Fn combos, Panasonic hotkeys, power button) still show up. While a keyboard
test is open the key devices are *grabbed*, so key presses do not reach
Chromium or the shutdown handler. Ctrl+W or the power button cannot end the
session in the middle of a test.

Touch, pen and trackpad are tested in the browser with Pointer Events, which
already give screen coordinates and pen pressure.
"""
import asyncio

try:
    import evdev
    from evdev import ecodes
except ImportError:  # lets the module import on Windows/macOS for UI development
    evdev = None
    ecodes = None


def classify(dev) -> str:
    caps = dev.capabilities()
    keys = set(caps.get(ecodes.EV_KEY, []))
    abs_codes = {c[0] if isinstance(c, tuple) else c for c in caps.get(ecodes.EV_ABS, [])}
    rel = set(caps.get(ecodes.EV_REL, []))
    try:
        props = set(dev.input_props())
    except Exception:
        props = set()
    direct = ecodes.INPUT_PROP_DIRECT in props

    if ecodes.BTN_TOOL_PEN in keys or ecodes.BTN_STYLUS in keys:
        return "pen"
    if ecodes.ABS_MT_POSITION_X in abs_codes or ecodes.ABS_X in abs_codes:
        if direct or (ecodes.BTN_TOUCH in keys and ecodes.BTN_TOOL_FINGER not in keys):
            return "touchscreen"
        if ecodes.BTN_TOOL_FINGER in keys:
            return "touchpad"
    if {ecodes.KEY_A, ecodes.KEY_Z, ecodes.KEY_SPACE} <= keys:
        return "keyboard"
    if ecodes.REL_X in rel or ecodes.ABS_X in abs_codes:
        return "mouse"  # includes absolute pointers; these are never grabbed
    if any(k < ecodes.BTN_MISC for k in keys):
        return "keys"  # power button, hotkey/Fn drivers, lid buttons
    return "other"


def list_devices():
    if evdev is None:
        return []
    out = []
    for path in evdev.list_devices():
        try:
            d = evdev.InputDevice(path)
            kind = classify(d)
            slots = next((i.max + 1 for c, i in d.capabilities().get(ecodes.EV_ABS, []) if c == ecodes.ABS_MT_SLOT), None)
            out.append({"path": path, "name": d.name, "kind": kind, "phys": d.phys or "", "bus": d.info.bustype,
                        "fingers": slots if kind == "touchscreen" else None})
            d.close()
        except OSError:
            continue
    return out


def _key_name(code):
    name = ecodes.KEY.get(code) or ecodes.BTN.get(code) or f"CODE_{code}"
    return name[0] if isinstance(name, (list, tuple)) else name


class KeySession:
    """Grabs every key-producing device and yields their events."""

    def __init__(self):
        self.devices = []
        self.queue: asyncio.Queue = asyncio.Queue()
        self.tasks = []
        if evdev is None:
            return
        for path in evdev.list_devices():
            try:
                d = evdev.InputDevice(path)
            except OSError:
                continue
            if classify(d) in ("keyboard", "keys"):
                try:
                    d.grab()
                except OSError:
                    pass
                self.devices.append(d)
            else:
                d.close()
        for d in self.devices:
            self.tasks.append(asyncio.create_task(self._reader(d)))

    async def _reader(self, dev):
        try:
            async for ev in dev.async_read_loop():
                if ev.type == ecodes.EV_KEY:
                    await self.queue.put({"t": "key", "key": _key_name(ev.code), "code": ev.code,
                                          "v": ev.value, "dev": dev.name})
                elif ev.type == ecodes.EV_MSC and ev.code == ecodes.MSC_SCAN:
                    # Scancodes arrive even for keys the kernel has no keycode for.
                    await self.queue.put({"t": "scan", "scan": hex(ev.value), "dev": dev.name})
        except (OSError, asyncio.CancelledError):
            pass

    async def events(self):
        while True:
            yield await self.queue.get()

    def ungrab(self):
        for d in self.devices:
            try:
                d.ungrab()
            except OSError:
                pass

    def close(self):
        for t in self.tasks:
            t.cancel()
        self.ungrab()
        for d in self.devices:
            try:
                d.close()
            except OSError:
                pass
