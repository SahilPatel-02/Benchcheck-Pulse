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
    got = ports.Tracker(interval=0).state()
    names = [p["name"] for p in got["ports"]]
    assert names == ["USB port 1", "USB port 2", "Ethernet", "HDMI"]  # no camera, no built-in screen
    assert got["uncertain"] is False
    assert got["ports"][0]["now"] and "Ultra Fit" in got["ports"][0]["detail"]
    assert not got["ports"][1]["now"] and got["usb_count"] == 2


def test_a_port_stays_ok_after_the_stick_is_removed(laptop):
    t = ports.Tracker(interval=0)
    assert t.state()["ports"][0]["ok"]
    import shutil
    shutil.rmtree(laptop / "sys/bus/usb/devices/1-0:1.0/usb1-port1/device")
    first = t.state()["ports"][0]
    assert first["ok"] and not first["now"] and first["detail"].startswith("Worked")
    t.reset()
    assert not t.state()["ports"][0]["ok"]


# ---- a Lenovo Legion 5 16IRX9: 3 USB and 2 USB-C sockets, but the BIOS lists six "outside" USB ports ----
@pytest.fixture
def legion(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("uses symlinks and ':' in file names")
    monkeypatch.setattr(util, "SYS_ROOT", str(tmp_path))
    monkeypatch.setattr(ports, "run", lambda *a, **k: (None, "", ""))
    monkeypatch.setattr(ports.radios, "run", lambda *a, **k: (None, "", ""))
    monkeypatch.setattr(ports, "_built_in", set())
    monkeypatch.setattr(ports, "_looked", False)
    put(tmp_path, "/sys/bus/usb/devices/usb1/speed", "480")
    put(tmp_path, "/sys/bus/usb/devices/usb2/speed", "10000")
    for n in range(1, 6):
        put(tmp_path, f"/sys/bus/usb/devices/1-0:1.0/usb1-port{n}/connect_type", "hotplug")
    put(tmp_path, "/sys/bus/usb/devices/2-0:1.0/usb2-port4/connect_type", "hotplug")
    for n in (0, 1):
        put(tmp_path, f"/sys/class/typec/port{n}/power_role", "source [sink]" if n else "[source] sink")
    return tmp_path


def plug(root, bus, n, name="Stick", maker="0781"):
    base = f"/sys/bus/usb/devices/{bus}-0:1.0/usb{bus}-port{n}/device"
    for f, v in (("idVendor", maker), ("product", name), ("speed", "480" if bus == 1 else "5000")):
        put(root, f"{base}/{f}", v)


def usb(state):
    return [(p["name"], p["ok"]) for p in state["ports"] if p["kind"] in ("usb", "usbc")]


def test_usb_c_sockets_are_not_counted_twice(legion):
    assert usb(ports.Tracker(interval=0).state()) == [("USB port 1", False), ("USB port 2", False), ("USB port 3", False),
                                                      ("USB-C port 1", False), ("USB-C port 2", False)]


def test_one_plug_in_usb_c_turns_one_port_green(legion):
    t = ports.Tracker(interval=0)
    t.poll(0)
    plug(legion, 2, 4, "AX88179B")
    t.poll(10)
    put(legion, "/sys/class/typec/port0-partner/x")
    t.poll(11)
    got = t.state()
    assert [n for n, ok in usb(got) if ok] == ["USB-C port 1"] and got["usb_count"] == 3
    assert "AX88179B" in next(p for p in got["ports"] if p["id"] == "typec:port0")["detail"]


def test_a_charger_and_a_stick_plugged_in_separately_stay_separate(legion):
    t = ports.Tracker(interval=0)
    t.poll(0)
    put(legion, "/sys/class/typec/port1-partner/x")
    t.poll(10)
    plug(legion, 1, 2)
    t.poll(30)
    got = t.state()
    assert [n for n, ok in usb(got) if ok] == ["USB port 1", "USB-C port 2"]
    assert "Charger connected" in got["ports"][4]["detail"]


def test_a_usb3_hub_in_one_socket_is_one_port(legion):
    t = ports.Tracker(interval=0)
    t.poll(0)
    plug(legion, 1, 2, "Hub", "05e3")
    plug(legion, 2, 4, "Hub", "05e3")
    t.poll(10)
    assert [n for n, ok in usb(t.state()) if ok] == ["USB port 1"]


def test_corrections_are_kept_for_the_model(legion, tmp_path):
    folder = lambda: str(tmp_path / "stick")  # noqa: E731
    put(legion, "/sys/class/drm/card0-HDMI-A-1/status", "disconnected")
    t = ports.Tracker(interval=0, settings=ports.Settings(folder, "LENOVO 83DG"))
    t.correct(usb=2, hide="video:HDMI")
    again = ports.Tracker(interval=0, settings=ports.Settings(folder, "LENOVO 83DG")).state()
    assert again["usb_count"] == 2 and again["usb_guess"] == 3 and again["hidden"] == 1
    assert "HDMI" not in [p["name"] for p in again["ports"]]
    assert ports.Tracker(interval=0, settings=ports.Settings(folder, "Other")).state()["usb_count"] == 3


def test_the_headphone_jack_only_passes_after_a_real_plug(legion, monkeypatch):
    says = ["on"]
    text = "numid=1,iface=CARD,name='Headphone Jack'\n  ; type=BOOLEAN\n  : values={}\nnumid=2,iface=CARD,name='Headset Mic Phantom Jack'\n  : values=on\n"
    monkeypatch.setattr(ports, "run", lambda cmd, **k: (0, "card 0: PCH" if cmd[0] == "aplay" else text.format(says[0]), ""))
    t = ports.Tracker(interval=0)

    def jack():
        return next(p for p in t.state()["ports"] if p["kind"] == "jack")
    assert not jack()["ok"] and not jack()["ok"] and "Take the plug out" in jack()["detail"]
    says[0] = "off"
    assert not jack()["ok"]
    says[0] = "on"
    assert not jack()["ok"]             # one reading may be a blip
    assert jack()["ok"]


def test_a_network_chip_without_a_socket_is_reported(legion):
    put(legion, "/sys/bus/pci/devices/0000:06:00.0/class", "0x020000")
    port = next(p for p in ports.Tracker(interval=0).state()["ports"] if p["kind"] == "ethernet")
    assert port["manual"] and "Test it in Windows" in port["detail"]
