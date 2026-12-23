"""The ports list is built from a made-up /sys tree, like a real laptop's."""
import os

import pytest

from backend import util
from backend.probes import ports


def put(root, path, text=""):
    f = root / path.lstrip("/")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


@pytest.fixture
def laptop(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("uses symlinks and ':' in file names")
    monkeypatch.setattr(util, "SYS_ROOT", str(tmp_path))
    monkeypatch.setattr(ports, "run", lambda *a, **k: (None, "", ""))
    monkeypatch.setattr(ports.radios, "run", lambda *a, **k: (None, "", ""))
    put(tmp_path, "/sys/bus/usb/devices/usb1/speed", "480")
    put(tmp_path, "/sys/bus/usb/devices/usb2/speed", "10000")

    def port(bus, n, connect_type, peer=None):
        base = f"/sys/bus/usb/devices/{bus}-0:1.0/usb{bus}-port{n}"
        put(tmp_path, base + "/connect_type", connect_type)
        if peer:
            os.symlink(f"../../{peer}", tmp_path / (base.lstrip("/") + "/peer"))
        return base

    a = port(1, 1, "hotplug", "usb2-port1")
    port(2, 1, "hotplug", "usb1-port1")
    port(1, 2, "hotplug")
    camera = port(1, 3, "hardwired")
    port(1, 4, "not used")
    put(tmp_path, a + "/device/idVendor", "0781")
    put(tmp_path, a + "/device/product", "Ultra Fit")
    put(tmp_path, a + "/device/speed", "480")
    put(tmp_path, camera + "/device/idVendor", "0bda")
    put(tmp_path, camera + "/device/product", "Integrated Webcam")
    put(tmp_path, "/sys/class/drm/card0-eDP-1/status", "connected")
    put(tmp_path, "/sys/class/drm/card0-HDMI-A-1/status", "disconnected")
    put(tmp_path, "/sys/class/net/eno1/device/x")
    put(tmp_path, "/sys/class/net/eno1/carrier", "0")
    return tmp_path


def test_only_real_sockets_are_listed(laptop):
    got = ports.collect()
    names = [p["name"] for p in got["ports"]]
    assert names == ["USB port 1", "USB port 2", "Ethernet", "HDMI"]  # no camera, no built-in screen
    assert got["uncertain"] is False
    assert got["ports"][0]["now"] and "Ultra Fit" in got["ports"][0]["detail"]
    assert not got["ports"][1]["now"] and "USB 2" in got["ports"][1]["detail"]


def test_a_port_stays_ok_after_the_stick_is_removed(laptop):
    t = ports.Tracker(interval=60)
    assert t.state()["ports"][0]["ok"]
    import shutil
    shutil.rmtree(laptop / "sys/bus/usb/devices/1-0:1.0/usb1-port1/device")
    first = t.state()["ports"][0]
    assert first["ok"] and not first["now"] and first["detail"].startswith("Worked")
    t.reset()
    assert not t.state()["ports"][0]["ok"]
