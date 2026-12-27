from backend import screen_scale


def test_small_sharp_screens_are_drawn_larger():
    assert screen_scale.scale(2160, 1440, 25) == 1.5        # CF-33, 12 inch
    assert screen_scale.scale(1920, 1080, 34) == 1.0        # 15.6 inch laptop
    assert screen_scale.scale(3840, 2160, 34) == 2.25
    assert screen_scale.scale(1366, 768, 29) == 1.0
    assert screen_scale.scale(1280, 800, 0) == 1.0          # virtual machine, size unknown


def test_the_built_in_screen_wins(tmp_path, sysroot):
    sysroot({"/sys/class/drm/card0-HDMI-A-1/status": "connected", "/sys/class/drm/card0-HDMI-A-1/modes": "1920x1080",
             "/sys/class/drm/card0-eDP-1/status": "connected", "/sys/class/drm/card0-eDP-1/modes": "2160x1440\n1920x1080"})
    edid = bytearray(128)
    edid[21] = 25
    (tmp_path / "sys/class/drm/card0-eDP-1/edid").write_bytes(edid)
    assert screen_scale.built_in_screen() == (2160, 1440, 25)
