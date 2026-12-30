"""The troubleshooting layer: is anything wrong with the test program or the unit, and what to do.

check()     a list of {title, status: ok | warn | bad, detail, fix, action}
details()   the technical text behind it, for whoever is solving the problem
save_log()  writes everything to the pen drive so it can be sent to someone
"""
import json
import os
import time

from . import report
from .probes import audio, battery, radios, storage, sysinfo
from .util import live_medium_disk, read, run

SERVICES = [("pulse", "Test program", "restart-app"), ("pulse-kiosk", "Dashboard", "restart-dashboard"),
            ("pulse-audio", "Sound system", "restart-sound")]
ACTIONS = {
    "restart-dashboard": ["systemctl", "restart", "pulse-kiosk"],
    "restart-sound": ["systemctl", "restart", "pulse-audio"],
    "restart-app": ["systemctl", "--no-block", "restart", "pulse"],
}


def item(title, status, detail, fix="", action=""):
    return {"title": title, "status": status, "detail": detail, "fix": fix, "action": action}


def _services():
    out = []
    for unit, title, action in SERVICES:
        rc, state, _ = run(["systemctl", "is-active", unit], timeout=5)
        if rc is None:
            continue  # no systemd (a developer's computer)
        up = state.strip() == "active"
        out.append(item(title, "ok" if up else "bad", "Running" if up else "Not running",
                        "" if up else "Press Restart. If it stops again, save a support log.", "" if up else action))
    return out


def _sound():
    d = audio.list_devices()
    if not d["server"]:
        return item("Sound", "bad", "The sound system is not answering.", "Press Restart.", "restart-sound")
    if not d["sinks"]:
        return item("Sound", "bad", "No speaker found.", "Check that audio is enabled in the BIOS. If it is, the sound chip may be faulty.")
    if not d["sources"]:
        return item("Sound", "warn", "No microphone found.", "Some units have none. If this one should, check the BIOS.")
    return item("Sound", "ok", "Speaker and microphone found.")


def _drives():
    data = storage.collect()
    if not data["drives"]:
        return item("Drives", "warn", "No internal drive can be seen.", data.get("hint", ""))
    bad = [d for d in data["drives"] if d["verdict"] == "bad"]
    if bad:
        return item("Drives", "bad", f"{len(bad)} drive is failing.", "Replace the drive. Open the Storage test for the reason.")
    return item("Drives", "ok", f"{len(data['drives'])} drive(s) answering.")


def _network():
    blocked = [r for r in radios.rfkill() if r["hard_blocked"]]
    if blocked:
        return item("Wireless", "warn", "Wireless is switched off by a hardware switch or the BIOS.",
                    "Turn on the wireless switch, or enable wireless in the BIOS.")
    if not radios.wifi_interfaces():
        return item("Wireless", "warn", "No Wi-Fi adapter found.", "Check the BIOS and that the card is fitted.")
    return item("Wireless", "ok", "Wi-Fi adapter found.")


def _report_drive():
    t = report.find_target()
    if t.get("persistent"):
        return item("Saving reports", "ok", "Reports are saved on the pen drive.")
    return item("Saving reports", "warn", "Reports would be lost at shutdown.",
                "Plug in a second USB stick, or write the pen drive again (Rufus: DD Image mode).")


def _failed_units():
    rc, out, _ = run(["systemctl", "--failed", "--plain", "--no-legend"], timeout=10)
    names = [ln.split()[0] for ln in (out or "").splitlines() if ln.split()]
    if rc is None:
        return None
    if names:
        return item("Start-up", "warn", "Failed to start: " + ", ".join(names), "Save a support log and send it for a look.")
    return item("Start-up", "ok", "Everything started normally.")


def check() -> dict:
    checks = _services()
    for fn in (_sound, _drives, _network, _report_drive, _failed_units):
        try:
            r = fn()
        except Exception as e:  # one broken check must not hide the others
            r = item(fn.__name__.strip("_").replace("_", " ").title(), "warn", f"Could not be checked: {e}")
        if r:
            checks.append(r)
    packs = battery.collect().get("packs", [])
    checks.append(item("Battery", "ok" if packs else "warn", "Battery found." if packs else "No battery found.",
                       "" if packs else "Check that a battery is fitted and seated."))
    safe = "nomodeset" in (read("/proc/cmdline", "") or "").split()
    checks.append(item("Start mode", "warn" if safe else "ok", "Safe graphics mode" if safe else "Normal mode",
                       "Restart and pick the first menu entry to test at full graphics." if safe else ""))
    return {"checks": checks}


DETAIL_COMMANDS = [
    ("Recent errors from the system", ["dmesg", "--level=err,crit,alert,emerg"]),
    ("Test program messages", ["journalctl", "-u", "pulse", "-u", "pulse-kiosk", "-u", "pulse-audio", "-n", "60", "--no-pager"]),
    ("Drives", ["lsblk", "-o", "NAME,SIZE,MODEL,TRAN,TYPE,MOUNTPOINT"]),
]
LOG_COMMANDS = DETAIL_COMMANDS + [
    ("Kernel log", ["dmesg"]), ("Full journal", ["journalctl", "-b", "--no-pager", "-n", "2000"]),
    ("PCI devices", ["lspci", "-nnk"]), ("USB devices", ["lsusb"]), ("Failed services", ["systemctl", "--failed"]),
    ("USB tree", ["lsusb", "-t"]), ("Network cards", ["ip", "-d", "link"]),
    ("Network drivers", ["sh", "-c", "ls -l /sys/class/net/*/device/driver; grep . /sys/class/net/*/carrier /sys/class/net/*/speed"]),
    ("USB sockets", ["sh", "-c", "grep . /sys/bus/usb/devices/*/usb*-port*/connect_type"]),
    ("Serial ports", ["sh", "-c", "ls -l /sys/class/tty | grep -v virtual"]),
    ("Cameras", ["sh", "-c", "grep . /sys/class/video4linux/*/name; for d in /sys/bus/acpi/devices/*; do "
                 "[ \"$(cat $d/status 2>/dev/null)\" = 15 ] && echo $(basename $d); done"]),
    ("Battery", ["sh", "-c", "grep . /sys/class/power_supply/*/* 2>/dev/null; dmidecode -t 22"]),
    ("Sound cards", ["aplay", "-l"]), ("Inputs", ["cat", "/proc/bus/input/devices"]),
]


def _output(cmd):
    _, out, err = run(cmd, timeout=20)
    return (out or err or "").strip()


def _drive_list() -> str:
    """Every drive on the unit in one line each, with the pen drive named as such, and why an internal one is missing."""
    try:
        disks = json.loads(run(["lsblk", "-J", "-d", "-o", "NAME,SIZE,MODEL,TRAN,TYPE"], timeout=10)[1] or "{}").get("blockdevices", [])
    except json.JSONDecodeError:
        disks = []
    pen, lines = live_medium_disk(), []
    for d in disks:
        if d.get("type") != "disk" or d["name"].startswith("zram"):        # the pen drive's own system image, and the small CD that some pen drives pretend to be
            continue
        what = "the Pulse pen drive" if d["name"] == pen else "on USB" if d.get("tran") == "usb" else "inside the unit"
        lines.append(f"{(d.get('model') or 'Unknown').strip()}  {d.get('size', '')}  {what}  (/dev/{d['name']})")
    found = storage.collect()
    if not found["drives"]:
        lines.append("\nNo drive inside the unit can be seen. " + found.get("hint", ""))
    return "\n".join(lines)


# Harmless lines that only hide the real ones: the browser looking for desktop services that a test system
# does not have, and SanDisk's built-in "CD" on some pen drives.
NOISE = ("dbus/", "dev sr0", "SGX disabled", "Failed to probe lspcon", "crashpad", "ssl_client_socket")


def _lines(cmd) -> str:
    return "\n".join([ln for ln in _output(cmd).splitlines() if ln != "-- No entries --" and not any(n in ln for n in NOISE)][-40:]) or "Nothing. That is good."


def details() -> dict:
    """The technical part of the Troubleshoot screen. Each section says in plain words what it is for."""
    return {"sections": [
        {"title": "Drives", "text": _drive_list(),
         "note": "Use this when Storage finds nothing. It shows whether the drive is missing, or hidden by a BIOS setting."},
        {"title": "Hardware errors", "text": _lines(DETAIL_COMMANDS[0][1]),
         "note": "Faults the unit itself reported since it was switched on. \"I/O error\" with a drive name means a bad drive, "
                 "\"usb ... error\" a bad port or cable, \"thermal\" overheating, \"Machine check\" a processor or memory fault."},
        {"title": "Pulse messages", "text": _lines(DETAIL_COMMANDS[1][1]),
         "note": "Only for problems with Pulse itself, such as a test that does not open. Save a support log and send it."},
    ]}


def save_log() -> dict:
    target = report.find_target()
    unit = report.unit_name(sysinfo.dmi())
    folder = os.path.join(target["dir"], unit)
    os.makedirs(folder, exist_ok=True)
    name = f"{unit}_support_{time.strftime('%Y%m%d-%H%M%S')}.txt"
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        for c in check()["checks"]:
            f.write(f"[{c['status']}] {c['title']}: {c['detail']} {c['fix']}\n")
        for title, cmd in LOG_COMMANDS:
            f.write(f"\n\n===== {title}: {' '.join(cmd)}\n{_output(cmd)}\n")
        for d in storage.list_disks():
            f.write(f"\n\n===== SMART {d['name']}\n{_output(['smartctl', '-x', '/dev/' + d['name']])}\n")
    if hasattr(os, "sync"):
        os.sync()
    return {"file": f"{unit}/{name}", "where": target["where"], "persistent": target["persistent"]}
