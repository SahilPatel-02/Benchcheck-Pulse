"""Built-in cameras, including the ones Linux can see but not use.

Most cameras are ordinary USB cameras and show up in the browser. The rear camera of some
tablets (for example the first CF-33) is a bare sensor wired to the Intel imaging chip inside the
processor. Only the Windows driver turns that into a picture, so Pulse reports that it is there
and how to test it, instead of saying that it is missing.
"""
import re

from ..util import listdir, read

# Intel imaging chips (PCI ids): IPU3, IPU6 and later.
INTEL_IMAGING = {"0x9d32", "0x1919", "0x9a19", "0x4e19", "0x465d", "0x462e", "0xa75d", "0x7d19", "0x645d", "0xb05d"}
SENSORS = {"INT33BE": "OV5693", "INT3474": "OV2740", "INT3477": "OV8858", "INT3479": "OV5670", "INT347A": "OV8865", "INT347E": "OV7251"}
SENSOR_RE = re.compile(r"^(INT33BE|INT3474|INT3477|INT3479|INT347A|INT347E|OVTI\w{4}|SONY\w{4}|HIMX\w{4}|GCTI\w{4}|SSLC\w{4}):")


def collect() -> dict:
    working = sorted({read(f"/sys/class/video4linux/{v}/name", "") for v in listdir("/sys/class/video4linux")
                      if read(f"/sys/class/video4linux/{v}/index", "0") == "0"} - {""})
    working = [n for n in working if not re.match(r"ipu\d|ipu3|intel.?ipu", n, re.I)]
    imaging = any(read(f"/sys/bus/pci/devices/{d}/vendor") == "0x8086" and read(f"/sys/bus/pci/devices/{d}/device") in INTEL_IMAGING
                  for d in listdir("/sys/bus/pci/devices"))
    sensors = []
    for d in listdir("/sys/bus/acpi/devices"):  # what the BIOS says is fitted (status 15 = present and working)
        m = SENSOR_RE.match(d)
        if m and read(f"/sys/bus/acpi/devices/{d}/status") == "15":
            hid = m.group(1)
            sensors.append(SENSORS.get(hid) or (f"OV{hid[4:].lstrip('0')}" if hid.startswith("OVTI") else hid))
    return {"usb": working, "windows_only": {"sensors": sorted(set(sensors))} if imaging or sensors else None}
