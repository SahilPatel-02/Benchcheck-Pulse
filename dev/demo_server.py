"""Preview the Pulse screens on any computer, with made-up laptop data.

    python dev/demo_server.py          then open http://127.0.0.1:8090 in a browser

Nothing is tested for real: the unit is a pretend Lenovo laptop, so this is only for looking at the
screens and trying the buttons. (The keyboard, sound and drive tests need the real USB image.)
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn  # noqa: E402

from backend import app as appmod, jobs  # noqa: E402
from backend.probes import audio, battery, cameras, facts, gps, input_events, leds, locks, ports, radios, storage, sysinfo  # noqa: E402

DEMO_SYSTEM = {
    "dmi": {"sys_vendor": "LENOVO", "product_name": "83DG", "product_version": "Legion 5 16IRX9", "product_serial": "DEMO0001",
            "product_sku": "LENOVO_MT_83DG", "product_family": "Legion 5 16IRX9", "board_vendor": "LENOVO", "board_name": "LNVNB161216",
            "board_version": "SDK0T76461", "board_serial": "DEMO0001B", "bios_vendor": "LENOVO", "bios_version": "NMCN36WW",
            "bios_date": "03/09/2024", "chassis_type": "10", "chassis_serial": "DEMO0001", "chassis_name": "Notebook"},
    "cpu": {"model": "Intel(R) Core(TM) i9-14900HX", "threads": 32, "cores": 24},
    "memory": {"total_gb": 31.1, "installed_gb": 32, "modules": [
        {"slot": "DIMM A", "size": "16 GB", "type": "DDR5", "speed": "5600 MT/s", "manufacturer": "SK Hynix", "part": "HMCG78AGBSA095N", "serial": "4A2B9C10"},
        {"slot": "DIMM B", "size": "16 GB", "type": "DDR5", "speed": "5600 MT/s", "manufacturer": "SK Hynix", "part": "HMCG78AGBSA095N", "serial": "4A2B9C77"}]},
    "gpu": ["Intel UHD Graphics"], "displays": [{"connector": "eDP-1", "resolution": "2560x1600", "built_in": True, "maker": "BOE", "model": "NE160QDM-NZ1", "type": "IPS",
                                                 "bits": 8, "inches": 16.0, "hz": 165, "made": 2023}],
}
DEMO_BATTERY = {"ac_online": True, "charger": {"kind": "usbc", "max_w": 70, "text": "USB-C charger, up to 70 W (20 V, 3.5 A)"},
                "packs": [{"name": "BAT0", "status": "Not charging", "charge_pct": 77, "health_pct": 92.7, "verdict": "good", "unit": "Wh",
                "design": 80.0, "full": 74.2, "now": 57.2, "cycles": 268, "manufacturer": "COSMX", "model": "L23X4PK5", "serial": "0001", "technology": "Li-poly", "voltage_v": 16.18,
                "design_voltage_v": 15.44, "watts": None, "minutes": None, "made_on": "", "charge_limit_pct": None, "note": ""}]}
DEMO_BATTERY["packs"][0].update(zip(("state", "state_text"), battery.explain("Not charging", 77, None, True, None, True)))
_DRIVE = {"serial": "DEMO123", "firmware": "5B2QGXA7", "smart_passed": True, "power_on_hours": 1204, "power_cycles": 301, "temperature_c": 38, "reallocated": 0, "pending": 0,
          "uncorrectable": 0, "nvme_used_pct": 3, "nvme_media_errors": 0, "verdict": "good", "reasons": [], "transport": "nvme"}
DEMO_STORAGE = {"drives": [{**_DRIVE, "model": "WDC WDS500G2B0C-00PXH0", "capacity_gb": 500, "device": "nvme0n1", "size": "500 GB"},
                           {**_DRIVE, "model": "SAMSUNG MZVL21T0HCLR-00BL2", "capacity_gb": 1024, "device": "nvme1n1", "size": "1 TB"}]}
DEMO_INPUTS = [{"kind": "keyboard", "name": "AT Translated Set 2 keyboard", "bus": 0x11, "phys": "isa0060/serio0/input0"},
               {"kind": "keyboard", "name": "USB Receiver", "bus": 3, "phys": "usb-0000:00:14.0-2/input0"}, {"kind": "keyboard", "name": "USB Receiver", "bus": 3, "phys": "usb-0000:00:14.0-2/input1"},
               {"kind": "mouse", "name": "USB Receiver Mouse", "bus": 3, "phys": "usb-0000:00:14.0-2/input1"}, {"kind": "touchpad", "name": "ELAN Touchpad", "bus": 0x18, "phys": "i2c-ELAN"}]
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
DEMO_STICK = {"name": "SanDisk Cruzer", "speed": "USB 2.0", "maker": "0781", "hub": False}
ports.other_places = lambda sockets: []
ports.usb_sockets = lambda: ([{"id": f"usb:{n}", "main": True, "usb3": n == 1, "typec": "", "device": DEMO_STICK if n == 2 else None} for n in range(1, 6)], False)
ports.typec_ports = lambda: {"port0": {"partner": True, "charging": True}, "port1": {"partner": False, "charging": False}}
ports.other_ports = lambda _: [
    {"id": "eth:eno1", "kind": "ethernet", "name": "Ethernet", "now": False, "detail": "No cable link. Plug in a live network cable · Realtek RTL8111/8168"},
    {"id": "video:HDMI", "kind": "video", "name": "HDMI", "now": False, "detail": "Connect a monitor or TV"},
    {"id": "sd", "kind": "sd", "name": "Memory card reader", "now": False, "detail": "Insert an SD card"},
    {"id": "jack", "kind": "jack", "name": "Headphone jack", "now": False, "detail": "Plug headphones in"}]
facts.wifi = lambda: {"gen": "Wi-Fi 6E", "card": "Intel AX211"}
facts.sound = lambda: "Realtek ALC287"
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
_collect = facts.collect
facts.collect = lambda: {**_collect(), "bluetooth": True, "cameras": {"usb": ["Integrated Camera: Integrated C"], "windows_only": None, "rear": None}}


@jobs.register("charge_test")
def demo_charge(job, target="", seconds: int = 60):
    series = []
    for i in range(20):
        series.append(round(min(52, 8 + i * 6) + i % 3, 1))
        job.update(progress=i * 5, series=series[:], message=f"{series[-1]} W into the battery")
        time.sleep(0.15)
        if job.cancelled():
            break
    return battery.judge(series, max(series), DEMO_BATTERY, DEMO_BATTERY["charger"], True)


appmod._cache.clear()

if __name__ == "__main__":
    uvicorn.run(appmod.app, host="127.0.0.1", port=int(os.environ.get("PORT", "8090")), log_level="warning")
