"""Accuracy checks for GPS, battery details, network sockets and Windows-only cameras."""
import os
import zipfile

import pytest

from backend import util
from backend.probes import battery, cameras, gps, ports, radios


def put(root, path, text=""):
    f = root / path.lstrip("/")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def link(root, path, target):
    f = root / path.lstrip("/")
    f.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, f)


@pytest.fixture
def unit(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("uses symlinks and ':' in file names")
    monkeypatch.setattr(util, "SYS_ROOT", str(tmp_path))
    for module in (radios, ports, battery, cameras):
        monkeypatch.setattr(module, "run", lambda *a, **k: (None, "", ""))
    monkeypatch.setattr(radios, "_chip_names", {})
    monkeypatch.setattr(ports, "_built_in", set())
    monkeypatch.setattr(ports, "_looked", False)
    monkeypatch.setattr(battery, "_dmi", None)
    return tmp_path


def nmea(body):
    total = 0
    for c in body.encode():
        total ^= c
    return f"${body}*{total:02X}\r\n".encode()


# ---- GPS ----
def test_position_and_satellites_of_every_system():
    raw = (nmea("GNGGA,123519,4807.038,N,01131.000,W,1,08,0.9,545.4,M,46.9,M,,") + nmea("GPGSV,3,1,11,03,03,111,41,04,15,270,22")
           + nmea("GLGSV,2,1,07,65,03,111,30") + nmea("GNRMC,123519,A,4807.038,N,01131.000,W,0,0,240126,,"))
    s = gps.summarise(gps.sentences(raw))
    assert s["fix"] and s["satellites"] == 18 and s["used"] == 8 and s["best_signal"] == 41
    assert (s["lat"], s["lon"]) == (48.1173, -11.516667) and s["utc"] == "2026-01-24 12:35 UTC"
    assert s["systems"] == ["GPS 11", "GLONASS 7"]


def test_no_position_without_a_fix_and_damaged_lines_are_ignored():
    assert gps.summarise(gps.sentences(nmea("GPGGA,,,,,,0,00,,,M,,M,,")))["fix"] is False
    assert gps.sentences(b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*00\r\n") == []


def test_ublox_chip_name():
    body = b"EXT CORE 3.01 (107888)".ljust(30, b"\0") + b"00080000".ljust(10, b"\0") + b"FWVER=SPG 3.01".ljust(30, b"\0") + b"MOD=NEO-M8N-0".ljust(30, b"\0")
    raw = b"noise\xb5\x62\x0a\x04" + len(body).to_bytes(2, "little") + body + b"\0\0"
    assert gps.ublox_version(raw) == ("u-blox M8 (NEO-M8N-0)", "SPG 3.01")
    assert gps.ublox_version(b"\xb5\x62\x0a\x04") is None


# ---- wired network ----
def card(root, name, driver, carrier, speed, bus="pci", **files):
    base = f"/sys/class/net/{name}"
    link(root, f"{base}/device/driver", f"/x/{driver}")
    link(root, f"{base}/device/subsystem", f"/x/{bus}")
    for k, v in {"carrier": carrier, "speed": speed, "flags": "0x1003", "type": "1", **files}.items():
        put(root, f"{base}/{k}", v)


def test_only_real_network_sockets_and_only_a_real_link(unit):
    card(unit, "enp0s31f6", "e1000e", "0", "-1")
    card(unit, "enx0011", "r8152", "1", "1000", bus="usb")
    card(unit, "wwan0", "cdc_mbim", "1", "-1", bus="usb")               # the 4G modem
    card(unit, "enp0s20f0u3", "cdc_ether", "1", "425", bus="usb")       # a modem posing as a network card
    card(unit, "enx00e0", "cdc_ncm", "0", "-1", bus="usb", **{"device/../idVendor": "0b95"})      # an ASIX network adapter
    card(unit, "wlp1s0", "iwlwifi", "1", "-1", uevent="DEVTYPE=wlan")
    got = [(p["name"], p["now"]) for p in ports.other_ports(False)]
    assert got == [("Ethernet", False), ("Ethernet (dock or USB adapter)", True), ("Ethernet (dock or USB adapter) 2", False)]


def test_a_link_without_a_speed_is_not_a_link(unit):
    card(unit, "eno1", "e1000e", "1", "-1")
    assert radios.ethernet()["ports"][0]["link"] is False


def test_a_camera_in_a_port_marked_as_outside_is_left_out(unit):
    base = "/sys/bus/usb/devices/1-0:1.0/usb1-port"
    put(unit, "/proc/uptime", "10.0 5.0")   # just started: also holds when another test's port tracker is still polling
    put(unit, "/sys/bus/usb/devices/usb1/speed", "480")
    for n in (1, 2):
        put(unit, f"{base}{n}/connect_type", "hotplug")
    put(unit, f"{base}1/device/idVendor", "04f2")
    put(unit, f"{base}1/device/1-1:1.0/bInterfaceClass", "0e")
    assert [s["id"] for s in ports.usb_sockets()[0]] == ["usb:usb1-port2"]


# ---- battery ----
def pack(root, **files):
    base = "/sys/class/power_supply/BAT0"
    data = {"type": "Battery", "status": "Discharging", "energy_full_design": 40_000_000, "energy_full": 30_000_000,
            "energy_now": 15_000_000, "power_now": 10_000_000, "voltage_now": 11_100_000, "serial_number": "00123", **files}
    for k, v in data.items():
        put(root, f"{base}/{k}", str(v))


DMI = "Handle 1\nPortable Battery\n\tName: CF-VZSU1A\n\tSBDS Serial Number: {}\n\tSBDS Manufacture Date: 2019-05-14\n"


def test_battery_power_time_and_date(unit, monkeypatch):
    pack(unit)
    monkeypatch.setattr(battery, "run", lambda *a, **k: (0, DMI.format("0123"), ""))
    b = battery.collect()["packs"][0]
    assert (b["health_pct"], b["watts"], b["minutes"], b["made_on"], b["note"]) == (75.0, 10.0, 90, "2019-05-14", "")


def test_battery_date_of_another_pack_is_not_shown(unit, monkeypatch):
    pack(unit)
    monkeypatch.setattr(battery, "run", lambda *a, **k: (0, DMI.format("9999"), ""))
    assert battery.collect()["packs"][0]["made_on"] == ""


def test_health_that_cannot_be_trusted_is_flagged(unit):
    pack(unit, energy_full=40_000_000, cycle_count=400)
    assert "Do not rely" in battery.collect()["packs"][0]["note"]


# ---- cameras ----
def test_windows_only_rear_camera(unit):
    assert cameras.collect() == {"usb": [], "windows_only": None, "rear": None}
    put(unit, "/sys/bus/pci/devices/0000:00:14.3/vendor", "0x8086")
    put(unit, "/sys/bus/pci/devices/0000:00:14.3/device", "0x9d32")
    put(unit, "/sys/bus/acpi/devices/INT3477:00/status", "15")
    put(unit, "/sys/bus/acpi/devices/OVTI5648:00/status", "0")      # listed by the BIOS, not fitted
    put(unit, "/sys/class/video4linux/video0/name", "Integrated Webcam")
    assert cameras.collect() == {"usb": ["Integrated Webcam"], "windows_only": {"sensors": ["OV8858"]}, "rear": None}


def test_camera_details_hold_the_wiring_but_never_the_windows_key(unit, tmp_path):
    put(unit, "/sys/class/dmi/id/product_name", "CF-33-1")
    for t in ("DSDT", "SSDT1", "MSDM", "dynamic/SSDT9"):
        put(unit, f"/sys/firmware/acpi/tables/{t}", t)
    name = cameras.save_details(str(tmp_path / "out"))
    z = zipfile.ZipFile(tmp_path / "out" / name)
    assert name.startswith("camera_CF-33-1_")
    assert sorted(z.namelist()) == ["acpi/DSDT.aml", "acpi/SSDT1.aml", "acpi/dynamic/SSDT9.aml", "info.txt"]
    assert "CF-33-1" in z.read("info.txt").decode()


class FakeJob:
    def update(self, **_):
        pass

    def cancelled(self):
        return False


def test_rear_camera_is_only_offered_on_the_cf33_and_not_with_secure_boot(unit, monkeypatch):
    put(unit, "/usr/lib/pulse/rear-camera/ov8858.ko")
    put(unit, "/sys/class/dmi/id/sys_vendor", "Panasonic Corporation")
    put(unit, "/sys/class/dmi/id/product_name", "CF-33-4")
    assert cameras.rear_support() is None
    put(unit, "/sys/class/dmi/id/product_name", "CF-33-1")
    assert cameras.rear_support() == {"secure_boot": False}
    put(unit, "/sys/firmware/efi/efivars/SecureBoot-8be4", "\x06\0\0\0\x01")
    started = []
    monkeypatch.setattr(cameras, "run", lambda cmd, **k: started.append(cmd) or (0, "", ""))
    assert "Secure Boot" in cameras.rear_camera(FakeJob())["error"] and not started


def test_rear_camera_takes_the_last_full_picture(unit, tmp_path, monkeypatch):
    put(unit, "/usr/lib/pulse/rear-camera/ov8858.ko")
    put(unit, "/sys/class/dmi/id/sys_vendor", "Panasonic Corporation")
    put(unit, "/sys/class/dmi/id/product_name", "CF-33-1")
    monkeypatch.setattr(cameras, "REAR_DIR", str(tmp_path / "rear"))
    monkeypatch.setattr(cameras, "WIDTH", 4)
    monkeypatch.setattr(cameras, "HEIGHT", 2)

    def fake(cmd, **_):
        if "--list" in cmd:
            return 0, "Available cameras:\n1: Internal back camera (\\_SB_.PCI0.LNK0)", ""
        if "--capture=30" in cmd:
            for n, size in ((0, 12), (1, 12), (2, 5)):      # the last file was cut off
                (tmp_path / "rear" / f"frame-{n}.bin").write_bytes(bytes(size))
        return 0, "", ""
    monkeypatch.setattr(cameras, "run", fake)
    assert cameras.rear_camera(FakeJob())["verdict"] == "good"
    assert cameras.last_frame(cameras.REAR_DIR).endswith("frame-1.bin")
