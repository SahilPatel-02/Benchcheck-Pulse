"""Small helpers shared by the probes.

BENCHCHECK_ROOT lets tests point every sysfs/procfs read at a fixture tree
instead of the real "/".
"""
import os
import shutil
import subprocess

SYS_ROOT = os.environ.get("BENCHCHECK_ROOT", "/")


def p(path: str) -> str:
    return os.path.join(SYS_ROOT, path.lstrip("/"))


def read(path: str, default=None):
    try:
        with open(p(path), encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def read_int(path: str, default=None):
    v = read(path)
    if v is None:
        return default
    try:
        return int(v)
    except ValueError:
        return default


def write(path: str, value) -> bool:
    try:
        with open(p(path), "w") as f:
            f.write(str(value))
        return True
    except OSError:
        return False


def listdir(path: str):
    try:
        return sorted(os.listdir(p(path)))
    except OSError:
        return []


def exists(path: str) -> bool:
    return os.path.exists(p(path))


def run(cmd, timeout=15):
    """Run a command, never raise. Returns (returncode, stdout, stderr).

    returncode is None when the tool is missing or timed out.
    """
    if shutil.which(cmd[0]) is None:
        return None, "", f"{cmd[0]} not installed"
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return None, "", "timed out"
    except OSError as e:
        return None, "", str(e)


def live_medium_disk():
    """Name of the disk the live system booted from (e.g. 'sdb'), or None.

    Used so the boot pen drive is never listed as the unit's own drive.
    """
    mounts = read("/proc/mounts", "") or ""
    for line in mounts.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in ("/run/live/medium", "/lib/live/mount/medium"):
            dev = os.path.basename(parts[0])
            return parent_disk(dev)
    return None


def parent_disk(dev: str) -> str:
    """'sdb1' -> 'sdb', 'nvme0n1p2' -> 'nvme0n1'. Falls back to the input."""
    if exists(f"/sys/class/block/{dev}/partition"):
        real = os.path.realpath(p(f"/sys/class/block/{dev}"))
        return os.path.basename(os.path.dirname(real))
    return dev
