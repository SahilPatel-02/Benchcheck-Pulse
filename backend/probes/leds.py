"""Screen backlight and keyboard backlight control."""
from ..util import listdir, read_int, write


def _entries(cls, filt=lambda n: True):
    out = []
    for name in listdir(f"/sys/class/{cls}"):
        if not filt(name):
            continue
        mx = read_int(f"/sys/class/{cls}/{name}/max_brightness")
        if mx is None:
            continue
        out.append({"name": name, "max": mx, "value": read_int(f"/sys/class/{cls}/{name}/brightness", 0)})
    return out


def collect():
    return {
        "screen": _entries("backlight"),
        "keyboard": _entries("leds", lambda n: "kbd_backlight" in n),
    }


def set_screen(name: str, percent: float) -> bool:
    for e in _entries("backlight"):
        if e["name"] == name:
            value = max(1, round(e["max"] * max(0.0, min(100.0, percent)) / 100))  # never fully black
            return write(f"/sys/class/backlight/{name}/brightness", value)
    return False


def set_keyboard(name: str, level: int) -> bool:
    for e in _entries("leds", lambda n: "kbd_backlight" in n):
        if e["name"] == name:
            return write(f"/sys/class/leds/{name}/brightness", max(0, min(e["max"], int(level))))
    return False
