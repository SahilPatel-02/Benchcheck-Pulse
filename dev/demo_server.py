"""Preview the Pulse screens on any computer, with made-up laptop data.

    python dev/demo_server.py          then open http://127.0.0.1:8090 in a browser

Nothing is tested for real: the unit is a pretend Dell laptop, so this is only for looking at the
screens and trying the buttons. (The keyboard, sound and drive tests need the real USB image.)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn  # noqa: E402

from backend import app as appmod  # noqa: E402
from backend.probes import audio, battery, cameras, gps, input_events, leds, locks, ports, radios, storage, sysinfo  # noqa: E402

DEMO_SYSTEM = {
    "dmi": {"sys_vendor": "Dell Inc.", "product_name": "Precision 3551", "product_version": "", "product_serial": "8KTTA82",
            "product_sku": "0A5C", "product_family": "Precision", "board_vendor": "Dell Inc.", "board_name": "0PCPNW",
            "board_version": "A00", "board_serial": "/8KTTA82/CNCMK0009400A4/", "bios_vendor": "Dell Inc.", "bios_version": "1.9.1",
            "bios_date": "03/09/2021", "chassis_type": "10", "chassis_serial": "8KTTA82", "chassis_name": "Notebook"},
    "cpu": {"model": "Intel(R) Core(TM) i7-10850H CPU @ 2.70GHz", "threads": 12},
    "memory": {"total_gb": 15.2, "installed_gb": 16, "modules": [
        {"slot": "DIMM A", "size": "8 GB", "type": "DDR4", "speed": "3200 MT/s", "manufacturer": "SK Hynix", "part": "HMA81GS6DJR8N-XN", "serial": "4A2B9C10"},
        {"slot": "DIMM B", "size": "8 GB", "type": "DDR4", "speed": "3200 MT/s", "manufacturer": "SK Hynix", "part": "HMA81GS6DJR8N-XN", "serial": "4A2B9C77"}]},
    "gpu": ["Intel UHD Graphics"], "displays": [{"connector": "eDP-1", "resolution": "1920x1080"}],
}
DEMO_BATTERY = {"ac_online": True, "packs": [{"name": "BAT0", "status": "Charging", "charge_pct": 86, "health_pct": 92, "verdict": "good", "unit": "Wh",
                "design": 68.0, "full": 62.6, "now": 53.8, "cycles": 214, "manufacturer": "SMP", "model": "DELL 7FHHV", "serial": "4123", "technology": "Li-ion", "voltage_v": 12.1, "design_voltage_v": 11.4, "watts": 31.5, "minutes": 17, "made_on": "2021-03-09", "charge_limit_pct": None, "note": ""}]}
DEMO_STORAGE = {"drives": [{"model": "Samsung SSD 980 PRO 512GB", "serial": "S5GXNX0T123", "firmware": "5B2QGXA7", "capacity_gb": 512, "smart_passed": True,
                "power_on_hours": 1204, "power_cycles": 301, "temperature_c": 38, "reallocated": 0, "pending": 0, "uncorrectable": 0,
                "nvme_used_pct": 3, "nvme_media_errors": 0, "verdict": "good", "device": "nvme0n1", "transport": "nvme", "size": "512G"}]}
DEMO_INPUTS = [{"kind": "keyboard", "name": "AT Translated Set 2 keyboard"}, {"kind": "touchpad", "name": "DELL09C2:00 0488:121F Touchpad"}]
DEMO_AUDIO = {"server": True, "default_sink": "spk", "default_source": "mic", "cards": "",
              "sinks": [{"name": "spk", "description": "Built-in Audio Speaker", "mute": False, "volume_pct": 85, "port": "speaker", "ports": []}],
              "sources": [{"name": "mic", "description": "Built-in Audio Digital Microphone", "mute": False, "volume_pct": 90, "port": "mic", "ports": []}]}

sysinfo.collect = lambda: DEMO_SYSTEM
battery.collect = lambda: DEMO_BATTERY
storage.collect = lambda: DEMO_STORAGE
input_events.list_devices = lambda: DEMO_INPUTS
leds.collect = lambda: {"screen": [], "keyboard": [{"name": "dell::kbd_backlight", "max": 2, "level": 0}]}
radios.rfkill = lambda: []
radios.wifi_interfaces = lambda: ["wlp60s0"]
audio.list_devices = lambda: DEMO_AUDIO
DEMO_PORTS = [("usb:1", "usb", "USB port 1", True, "Ultra Fit · USB 3.x 5 Gbps"), ("usb:2", "usb", "USB port 2", False, "USB 3 (fast): plug a USB stick in"),
              ("usb:3", "usbc", "USB-C port 1", False, "USB 3 (fast): plug a USB stick in"), ("eth:eno1", "ethernet", "Ethernet", False, "Plug in a live network cable"),
              ("video:HDMI", "video", "HDMI", False, "Connect a monitor or TV"), ("sd", "sd", "Memory card reader", False, "Insert an SD card"),
              ("jack", "jack", "Headphone jack", False, "Plug headphones in")]
ports.collect = lambda: {"uncertain": False, "ports": [dict(zip(("id", "kind", "name", "now", "detail"), x)) for x in DEMO_PORTS]}
radios.wifi_scan = lambda: {"ok": True, "count": 12, "networks": [{"ssid": "Workshop", "signal": -48.0}, {"ssid": "Office-5G", "signal": -63.0}, {"ssid": "Guest", "signal": -78.0}]}
radios.bluetooth_scan = lambda: {"ok": True, "count": 2, "devices": [{"addr": "x", "name": "Pixel 9"}, {"addr": "y", "name": "JBL Flip"}]}
radios.wwan = lambda: {"ok": False, "error": "No LTE/WWAN modem detected"}
gps.check = lambda: {"ok": True, "receivers": [{"kind": "chip", "where": "Separate GPS chip, wired inside the unit", "chip": "u-blox M8 (NEO-M8N-0)", "firmware": "SPG 3.01",
                     "fix": True, "satellites": 19, "used": 9, "lat": 40.689247, "lon": -74.044502, "altitude_m": "12.4", "utc": "2026-01-01 12:00 UTC",
                     "systems": ["GPS 11", "GLONASS 8"], "best_signal": 41}]}
cameras.collect = lambda: {"usb": ["Integrated Webcam"], "windows_only": {"sensors": ["OV8858"]}, "rear": {"secure_boot": False}}
DEMO_LOCKS = {"verdict": "account", "windows": ["Windows 11 Pro (build 22631)"], "problems": [], "notes": [], "drive": True, "bitlocker": False, "unreadable": False,
              "bios": {"admin": False, "power_on": False, "absolute": "Disabled"},
              "findings": [locks.finding("account", False, "School or work account added", "college.edu")]}
if os.environ.get("DEMO_LOCKS") == "bitlocker":
    DEMO_LOCKS.update(verdict="unknown", windows=[], findings=[], bitlocker=True, problems=["The drive is encrypted with BitLocker, so its Windows cannot be read."])
if os.environ.get("DEMO_LOCKS") == "locked":
    DEMO_LOCKS.update(verdict="locked", findings=[locks.finding("autopilot", True, "Windows Autopilot profile", "Registered to contoso.com"),
                                                  locks.finding("mdm", False, "MDM enrollment (Microsoft Intune)", "contoso.com · enrollment.manage.microsoft.com")])
locks.collect = lambda: {**DEMO_LOCKS, "tags": locks.make_tags(DEMO_LOCKS), "next": locks.next_step(DEMO_LOCKS)}
appmod._cache.clear()

if __name__ == "__main__":
    uvicorn.run(appmod.app, host="127.0.0.1", port=int(os.environ.get("PORT", "8090")), log_level="warning")
