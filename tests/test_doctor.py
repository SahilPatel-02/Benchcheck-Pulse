"""The technical details on the Troubleshoot screen."""
import json

from backend import doctor


def test_drive_list_names_the_pen_drive_and_says_why_nothing_else_is_there(monkeypatch):
    # The disks of a real Dell Precision 3551 in RAID mode, started from a SanDisk Cruzer.
    disks = [{"name": "loop0", "size": "1.1G", "type": "loop"}, {"name": "sda", "size": "7.5G", "model": "SanDisk Cruzer", "tran": "usb", "type": "disk"},
             {"name": "sr0", "size": "112M", "model": "SanDisk Cruzer", "tran": "usb", "type": "rom"}]
    monkeypatch.setattr(doctor, "run", lambda *a, **k: (0, json.dumps({"blockdevices": disks}), ""))
    monkeypatch.setattr(doctor, "live_medium_disk", lambda: "sda")
    monkeypatch.setattr(doctor.storage, "collect", lambda: {"drives": [], "hint": doctor.storage.HIDDEN_HINT})
    text = doctor._drive_list()
    assert "SanDisk Cruzer  7.5G  the Pulse pen drive" in text and "sr0" not in text and "loop0" not in text
    assert "BIOS setting hides it" in text


def test_harmless_lines_are_left_out(monkeypatch):
    log = "[3.9] I/O error, dev sr0, sector 57336\n[9.1] I/O error, dev nvme0n1, sector 8\nERROR:dbus/bus.cc:405] Failed to connect"
    monkeypatch.setattr(doctor, "run", lambda *a, **k: (0, log, ""))
    assert doctor._lines(["dmesg"]) == "[9.1] I/O error, dev nvme0n1, sector 8"
