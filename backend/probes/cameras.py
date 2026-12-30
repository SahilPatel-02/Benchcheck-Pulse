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

from .. import jobs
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
    return {"usb": working, "windows_only": {"sensors": sorted(set(sensors))} if imaging or sensors else None,
            "rear": rear_support()}


# ---------------- the CF-33 rear camera (see /usr/lib/pulse/rear-camera/README.md) ----------------
MODULES = "/usr/lib/pulse/rear-camera"
REAR_DIR = "/run/pulse-rear"
WIDTH, HEIGHT = 1280, 720
_last_log = []


def secure_boot() -> bool:
    for name in listdir("/sys/firmware/efi/efivars"):
        if name.startswith("SecureBoot-"):
            try:
                with open(p(f"/sys/firmware/efi/efivars/{name}"), "rb") as f:
                    return f.read()[-1:] == b"\x01"
            except OSError:
                return False
    return False


def rear_support():
    """None, or {"secure_boot": ...} when Pulse has rear camera drivers for this model."""
    dmi = "/sys/class/dmi/id"
    if (read(f"{dmi}/sys_vendor"), read(f"{dmi}/product_name")) != ("Panasonic Corporation", "CF-33-1") or not exists(f"{MODULES}/ov8858.ko"):
        return None
    return {"secure_boot": secure_boot()}


def _step(cmd, timeout):
    rc, out, err = run(cmd, timeout=timeout)
    text = "\n".join(t.strip() for t in (out, err) if t and t.strip())
    _last_log.append(f"$ {' '.join(cmd)}\n{text}\n(exit {rc})")
    return rc, text


def last_frame(folder: str):
    """The newest complete NV12 picture. The first ones are dark, because the exposure still adjusts."""
    size = WIDTH * HEIGHT * 3 // 2
    files = sorted(f for f in os.listdir(folder) if f.endswith(".bin") and os.path.getsize(os.path.join(folder, f)) == size)
    return os.path.join(folder, files[-1]) if files else None


@jobs.register("rear_camera")
def rear_camera(job: jobs.Job, target: str = ""):
    """Starts the drivers if needed and takes one picture."""
    support = rear_support()
    if not support:
        return {"verdict": "unknown", "error": "Pulse has no rear camera drivers for this model."}
    if support["secure_boot"]:
        return {"verdict": "unknown", "error": "Secure Boot is on, and it blocks these drivers. Turn it off in the BIOS setup for this test."}
    _last_log.clear()
    job.update(message="Starting the camera…", progress=10)
    rc, _ = _step(["pulse-rear-camera"], 40)
    if rc != 0:
        return {"verdict": "unknown", "error": "The camera drivers did not start."}
    listed = ""
    for _ in range(8):
        listed = _step(["cam", "--list"], 20)[1]
        if re.search(r"^\s*1:", listed, re.M) or job.cancelled():
            break
        time.sleep(1)
    number = next((m.group(1) for m in re.finditer(r"^\s*(\d+):(.*)$", listed, re.M) if "LNK0" in m.group(2) or "back" in m.group(2).lower()), None)
    if not number:
        return {"verdict": "unknown", "error": "The drivers started, but the camera did not answer."}
    job.update(message="Taking a picture…", progress=60)
    os.makedirs(REAR_DIR, exist_ok=True)
    for f in os.listdir(REAR_DIR):
        os.remove(os.path.join(REAR_DIR, f))
    _step(["cam", "--camera", number, "--stream", f"role=viewfinder,width={WIDTH},height={HEIGHT},pixelformat=NV12",
           "--capture=30", f"--file={REAR_DIR}/frame-#.bin"], 40)
    if not last_frame(REAR_DIR):
        return {"verdict": "unknown", "error": "The camera answered, but no picture arrived."}
    return {"verdict": "good", "width": WIDTH, "height": HEIGHT}


ACPI = "/sys/firmware/acpi/tables"
DETAIL_COMMANDS = [
    ("Kernel", ["uname", "-a"]),
    ("Secure Boot", ["sh", "-c", "od -An -t u1 /sys/firmware/efi/efivars/SecureBoot-*; cat /sys/kernel/security/lockdown"]),
    ("Intel devices", ["lspci", "-nnk", "-d", "8086:"]),
    ("Sensor and power chips", ["sh", "-c", "for d in /sys/bus/acpi/devices/*; do n=$(basename $d); case $n in INT3*|OVTI*|SONY*|HIMX*|GCTI*|SSLC*) "
                                "echo \"$n path=$(cat $d/path 2>/dev/null) status=$(cat $d/status 2>/dev/null) uid=$(cat $d/uid 2>/dev/null) "
                                "node=$(readlink $d/physical_node)\";; esac; done"]),
    ("I2C devices", ["sh", "-c", "for d in /sys/bus/i2c/devices/*; do echo \"$(basename $d) $(cat $d/name) driver=$(readlink $d/driver)\"; done"]),
    ("Power lines", ["sh", "-c", "for d in /sys/class/regulator/*; do echo \"$(cat $d/name) $(cat $d/state 2>/dev/null) $(cat $d/microvolts 2>/dev/null) users=$(cat $d/num_users)\"; done"]),
    ("Kernel options", ["sh", "-c", "grep -E 'IPU|INT3472|TPS68470|VIDEO_OV|MODULE_SIG|LOCKDOWN' /boot/config-$(uname -r)"]),
    ("Kernel messages", ["sh", "-c", "dmesg | grep -iE 'ipu|cio2|int34|tps68470|ov[0-9]{4}|camera|i2c|clk|regulator|module|imgu'"]),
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
    if _last_log:
        info.append("\n===== Last try with the rear camera\n" + "\n".join(_last_log))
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
