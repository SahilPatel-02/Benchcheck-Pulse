"""Built-in cameras, including the ones Linux can see but not use.

Most cameras are ordinary USB cameras and show up in the browser. The rear camera of some
tablets (for example the first CF-33) is a bare sensor wired to the Intel imaging chip inside the
processor. Linux has drivers for the chip and for many sensors, but it also needs to know how the
maker wired the sensor's power and reset lines, and that is different on every model. Until Pulse
has that for a model, it reports that the camera is there and how to test it in Windows, and
save_details() collects the wiring description from the BIOS so that support can be added.
"""
import os
import re
import time
import zipfile

from ..util import exists, listdir, p, read, run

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


ACPI = "/sys/firmware/acpi/tables"
DETAIL_COMMANDS = [
    ("Kernel", ["uname", "-a"]),
    ("Secure Boot", ["sh", "-c", "od -An -t u1 /sys/firmware/efi/efivars/SecureBoot-*; cat /sys/kernel/security/lockdown"]),
    ("Intel devices", ["lspci", "-nnk", "-d", "8086:"]),
    ("Sensor and power chips", ["sh", "-c", "for d in /sys/bus/acpi/devices/*; do n=$(basename $d); case $n in INT3*|OVTI*|SONY*|HIMX*|GCTI*|SSLC*) "
                                "echo \"$n path=$(cat $d/path 2>/dev/null) status=$(cat $d/status 2>/dev/null) uid=$(cat $d/uid 2>/dev/null) "
                                "node=$(readlink $d/physical_node)\";; esac; done"]),
    ("I2C devices", ["sh", "-c", "for d in /sys/bus/i2c/devices/*; do echo \"$(basename $d) $(cat $d/name) driver=$(readlink $d/driver)\"; done"]),
    ("Kernel options", ["sh", "-c", "grep -E 'IPU|INT3472|TPS68470|VIDEO_OV|MODULE_SIG|LOCKDOWN' /boot/config-$(uname -r)"]),
    ("Kernel messages", ["sh", "-c", "dmesg | grep -iE 'ipu|cio2|int34|tps68470|ov[0-9]{4}|camera|i2c'"]),
]


def save_details(folder: str) -> str:
    """Write one zip with what is needed to add this unit's camera. It only reads.

    From the BIOS tables only DSDT and SSDT (the hardware wiring) are copied. MSDM, which holds
    the Windows product key, and all other tables are left out.
    """
    model = re.sub(r"[^A-Za-z0-9-]+", "-", read("/sys/class/dmi/id/product_name", "") or "unit").strip("-") or "unit"
    name = f"camera_{model}_{time.strftime('%Y%m%d-%H%M%S')}.zip"
    os.makedirs(folder, exist_ok=True)
    info = [f"Model: {read('/sys/class/dmi/id/sys_vendor', '')} {read('/sys/class/dmi/id/product_name', '')} "
            f"{read('/sys/class/dmi/id/product_version', '')}", f"BIOS: {read('/sys/class/dmi/id/bios_version', '')}", f"Found: {collect()}"]
    for title, cmd in DETAIL_COMMANDS:
        _, out, err = run(cmd, timeout=20)
        info.append(f"\n===== {title}\n{(out or err or '').strip()}")
    with zipfile.ZipFile(os.path.join(folder, name), "w", zipfile.ZIP_DEFLATED) as z:
        for sub in ("", "/dynamic"):
            for t in listdir(ACPI + sub):
                if re.fullmatch(r"(DSDT|SSDT)\d*", t) and exists(f"{ACPI}{sub}/{t}"):
                    try:
                        with open(p(f"{ACPI}{sub}/{t}"), "rb") as f:
                            z.writestr(f"acpi{sub}/{t}.aml", f.read())
                    except OSError as e:
                        info.append(f"{t} could not be read: {e}")
        z.writestr("info.txt", "\n".join(info) + "\n")
    if hasattr(os, "sync"):
        os.sync()
    return name
