"""Internal drive health through smartctl's JSON output.

A drive that is failing can answer slowly, answer wrongly or not at all, so every drive is
read on its own (one bad drive must not hide the others), and the reasons for a verdict are
kept so the screen can say WHY. When no drive is found at all, the storage controllers are
listed with a hint (the most common cause is "RAID/Intel RST" mode in the BIOS, which hides
the drive from Linux until it is switched to AHCI).
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor

from ..util import live_medium_disk, run

# smartctl's exit status is a set of flags (man smartctl, "RETURN VALUES")
EXIT_FAILING = 1 << 3          # the drive's own SMART status says it is failing
EXIT_PREFAIL = 1 << 4          # a pre-fail attribute is at or below its threshold
EXIT_PAST_PREFAIL = 1 << 5     # an attribute was below its threshold in the past
EXIT_ERRORS_LOGGED = 1 << 6    # the drive's error log has entries
EXIT_SELFTEST_ERRORS = 1 << 7  # a self-test failed in the past
IO_ERROR_RE = re.compile(r"(I/O error|Buffer I/O error|failed command|exception Emask|UNC\b|medium error|critical medium|"
                         r"Unrecovered read error|nvme.*(timeout|abort|reset controller))", re.I)


def fmt_gb(gb: float) -> str:
    """Capacity the way it is sold: 512 GB, 1 TB."""
    if not gb:
        return ""
    return f"{round(gb / 1000, 1):g} TB" if gb >= 950 else f"{round(gb)} GB"


def parse_smart(j: dict) -> dict:
    attrs = {a.get("id"): a for a in j.get("ata_smart_attributes", {}).get("table", [])}

    def raw(i):
        a = attrs.get(i)
        return a.get("raw", {}).get("value") if a else None

    nvme = j.get("nvme_smart_health_information_log") or {}
    passed = j.get("smart_status", {}).get("passed")
    exit_status = (j.get("smartctl") or {}).get("exit_status") or 0
    failed_attrs = [a.get("name") for a in attrs.values() if a.get("when_failed") in ("now", "FAILING_NOW")]
    d = {
        "model": j.get("model_name", ""),
        "serial": j.get("serial_number", ""),
        "firmware": j.get("firmware_version", ""),
        "capacity_gb": round(j.get("user_capacity", {}).get("bytes", 0) / 1e9),
        "smart_passed": passed,
        "power_on_hours": j.get("power_on_time", {}).get("hours"),
        "power_cycles": j.get("power_cycle_count"),
        "temperature_c": j.get("temperature", {}).get("current"),
        "reallocated": raw(5),
        "pending": raw(197),
        "uncorrectable": raw(198),
        "nvme_used_pct": nvme.get("percentage_used"),
        "nvme_media_errors": nvme.get("media_errors"),
        "nvme_critical_warning": nvme.get("critical_warning"),
    }
    bad, warn = [], []
    if passed is False or exit_status & EXIT_FAILING:
        bad.append("The drive's own SMART check says it is FAILING.")
    if failed_attrs or exit_status & EXIT_PREFAIL:
        bad.append("A SMART health attribute is past its limit" + (f" ({', '.join(failed_attrs)})." if failed_attrs else "."))
    if (d["uncorrectable"] or 0) > 0:
        bad.append(f"{d['uncorrectable']} sectors cannot be read (uncorrectable).")
    if (d["nvme_media_errors"] or 0) > 0:
        bad.append(f"{d['nvme_media_errors']} NVMe media errors.")
    if d["nvme_critical_warning"]:
        bad.append("The NVMe drive reports a critical warning.")
    if (d["reallocated"] or 0) > 0:
        warn.append(f"{d['reallocated']} sectors have been remapped (reallocated).")
    if (d["pending"] or 0) > 0:
        warn.append(f"{d['pending']} sectors are waiting to be remapped (pending).")
    if (d["nvme_used_pct"] or 0) >= 80:
        warn.append(f"{d['nvme_used_pct']}% of the SSD's rated life is used.")
    if exit_status & EXIT_PAST_PREFAIL:
        warn.append("A SMART attribute was past its limit in the past.")
    if exit_status & EXIT_SELFTEST_ERRORS:
        warn.append("A drive self-test has failed before.")
    if exit_status & EXIT_ERRORS_LOGGED:
        warn.append("The drive's error log has entries.")
    d["reasons"] = bad + warn
    if bad:
        d["verdict"] = "bad"
    elif warn:
        d["verdict"] = "warn"
    elif passed is None:
        d["verdict"] = "unknown"
    else:
        d["verdict"] = "good"
    return d


def list_disks():
    _, out, _ = run(["lsblk", "-J", "-b", "-d", "-o", "NAME,MODEL,SIZE,TRAN,TYPE,RM"])
    try:
        devs = json.loads(out or "{}").get("blockdevices", [])
    except json.JSONDecodeError:
        return []
    skip = live_medium_disk()
    return [d for d in devs if d.get("type") == "disk" and d["name"] != skip
            and not d["name"].startswith(("loop", "zram", "sr", "ram", "nbd", "fd"))
            and not (d.get("tran") == "usb" and d.get("rm") in (True, "1"))  # test sticks and memory cards
            and int(d.get("size") or 0) > 0]


def kernel_io_errors(dmesg_text: str, name: str) -> list:
    """Lines in the kernel log that complain about this drive (read errors, resets, timeouts)."""
    hits = []
    for line in dmesg_text.splitlines():
        if name in line and IO_ERROR_RE.search(line):
            hits.append(re.sub(r"^\[\s*[\d.]+\]\s*", "", line).strip()[:160])
    return hits


def _smart_json(name: str):
    """(parsed JSON or None, error text). Retries once as a SATA drive behind a USB/SAS bridge."""
    last_err = ""
    for extra in ([], ["-d", "sat"]):
        rc, out, err = run(["smartctl", "-j", "-a", *extra, f"/dev/{name}"], timeout=40)
        last_err = err or last_err
        try:
            j = json.loads(out)
        except (json.JSONDecodeError, TypeError):
            continue
        if j.get("smart_status") is not None or j.get("model_name"):
            return j, ""
        if not extra:
            continue
    if rc is None and "timed out" in last_err:
        return None, "The drive did not answer within 40 seconds. A drive this slow is usually failing."
    return None, (last_err.strip() or "SMART data could not be read from this drive.")[:200]


def probe_drive(d: dict, dmesg_text: str = "") -> dict:
    j, err = _smart_json(d["name"])
    if j is not None:
        info = parse_smart(j)
    else:
        info = {"verdict": "unknown", "error": err, "reasons": [], "smart_passed": None}
    errs = kernel_io_errors(dmesg_text, d["name"])
    if errs:
        info["kernel_errors"] = errs[:5]
        info["reasons"] = list(info.get("reasons", [])) + [f"The kernel logged {len(errs)} read/IO problems on this drive."]
        if info["verdict"] in ("good", "unknown"):
            info["verdict"] = "warn"
    if info["verdict"] == "unknown" and info.get("error") and "did not answer" in info["error"]:
        info["verdict"] = "warn"
    size_bytes = int(d.get("size") or 0)
    gb = info.get("capacity_gb") or round(size_bytes / 1e9)
    info.update({"device": d["name"], "transport": d.get("tran") or "", "size": fmt_gb(gb), "capacity_gb": gb})
    if not info.get("model"):
        info["model"] = (d.get("model") or "").strip()
    return info


def controllers():
    """Storage controllers the PCI bus shows, to explain a missing drive."""
    _, out, _ = run(["lspci", "-nn"], timeout=10)
    return [re.sub(r"^\S+\s+", "", ln).strip() for ln in (out or "").splitlines()
            if re.search(r"SATA|RAID|Non-Volatile|NVM Express|Volume Management|SAS|Mass storage", ln, re.I)]


HIDDEN_HINT = ("The drive is there, but a BIOS setting hides it. Restart, press F2 (Dell) for the BIOS, "
               "change \"SATA/NVMe Operation\" from RAID On to AHCI/NVMe, apply, and start Pulse again. "
               "A Windows installation on the unit may not boot after this change, so do it on units being wiped.")


def hidden_by_bios(dmesg_text: str) -> bool:
    """The kernel says so itself when Intel RST RAID mode hides NVMe drives."""
    return bool(re.search(r"remapped NVMe|Switch your BIOS from RAID to AHCI", dmesg_text))


def no_drive_hint(ctrls: list, dmesg_text: str = "") -> str:
    if hidden_by_bios(dmesg_text):
        return HIDDEN_HINT
    text = " ".join(ctrls)
    if re.search(r"RAID|Volume Management|VMD|RST", text, re.I):
        return ("The storage controller is in RAID / Intel RST / VMD mode, which hides the drive from Linux. "
                "In the BIOS change the storage mode (\"SATA Operation\") to AHCI, save, and start again. "
                "Switching a unit that has Windows on it can stop Windows from booting, so only do that on a unit being wiped.")
    if not ctrls:
        return "No storage controller was found at all. The drive's connector or the controller may be faulty."
    return "A storage controller is present but no drive answered. Reseat the drive, or it may be dead."


def collect():
    disks = list_disks()
    _, dmesg_text, _ = run(["dmesg"], timeout=10)
    with ThreadPoolExecutor(max_workers=max(1, min(4, len(disks)))) as pool:
        drives = list(pool.map(lambda d: probe_drive(d, dmesg_text or ""), disks))
    out = {"drives": drives}
    if not drives:
        ctrls = controllers()
        out["controllers"] = ctrls
        out["hint"] = no_drive_hint(ctrls, dmesg_text or "")
        out["hidden"] = out["hint"] == HIDDEN_HINT or bool(re.search(r"RAID|Volume Management|VMD|RST", " ".join(ctrls), re.I))
    return out
