"""Works out how much larger than normal the dashboard should be drawn, for example 1.5 on a 12 inch 2160x1440 screen.

pulse-kiosk runs this before the browser starts, and it writes the browser's page zoom setting. A sharp small screen has many more dots per inch than a
normal one, so without this everything on it is tiny.
"""
import json
import math
import re
import sys

if __package__:
    from .util import listdir, p, read
else:                                        # run as a program by pulse-kiosk
    from util import listdir, p, read

COMFORTABLE_DPI = 130        # a 15.6 inch 1920x1080 screen is 141
MIN_WIDTH, MIN_HEIGHT = 1280, 720   # the dashboard needs at least this much room after scaling


def scale(width: int, height: int, width_cm: int) -> float:
    """Steps of a quarter, between 1 and 3."""
    dpi = width / (width_cm / 2.54) if width_cm > 5 else width / 14.0     # no size given: guess a laptop
    fits = min(width / MIN_WIDTH, height / MIN_HEIGHT, 3)
    wanted = round(dpi / COMFORTABLE_DPI * 4) / 4
    return max(1.0, min(wanted, int(fits * 4) / 4))


def built_in_screen():
    """(width, height, width in cm) of the first connected screen, the built-in one if there is one."""
    names = [d for d in listdir("/sys/class/drm") if re.match(r"card\d+-", d) and read(f"/sys/class/drm/{d}/status") == "connected"]
    names.sort(key=lambda d: not re.search(r"-(eDP|LVDS|DSI)-", d))
    for d in names:
        m = re.match(r"(\d+)x(\d+)", read(f"/sys/class/drm/{d}/modes", "") or "")
        if not m:
            continue
        try:
            with open(p(f"/sys/class/drm/{d}/edid"), "rb") as f:
                edid = f.read(128)
        except OSError:
            edid = b""
        return int(m.group(1)), int(m.group(2)), edid[21] if len(edid) > 21 else 0
    return None


def browser_settings(factor: float) -> str:
    """Chromium's preferences file with this page zoom. It counts zoom in steps of 1.2 times."""
    return json.dumps({"partition": {"default_zoom_level": {"x": math.log(factor, 1.2)}}})


if __name__ == "__main__":
    screen = built_in_screen()
    factor = scale(*screen) if screen else 1.0
    print(f"screen {screen}, drawing at {factor}x")
    with open(sys.argv[1], "w") as f:
        f.write(browser_settings(factor))
