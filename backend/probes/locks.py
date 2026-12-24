"""Signs that a company still manages this unit: MDM / Intune, Autopilot, Entra or domain join, Absolute.

What this can and cannot know:
  * It reads what the OLD Windows left on the drive, plus one firmware table. Nothing is written.
  * Autopilot registration itself is kept by Microsoft, not on the unit. A wiped drive has no trace of
    it, so this check can say "signs found" but never "not locked". The final test is Windows setup
    with internet: a locked unit asks for a company sign-in.

Verdicts:  locked   strong sign (Autopilot profile, Absolute agent): expect a lock after reinstalling
           managed  the old Windows belonged to a company; it may or may not be registered still
           none     a Windows was read and had no signs
           unknown  nothing could be read (wiped, encrypted, no drive)
"""
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ..util import exists, p, read, run
from .storage import list_disks

READER = str(Path(__file__).with_name("hive_reader.py"))
SOFTWARE_KEYS = [
    r"Microsoft\Enrollments",
    r"Microsoft\Provisioning\Diagnostics\AutoPilot",
    r"Microsoft\Provisioning\AutopilotPolicyCache",
    r"Microsoft\SMS\Mobile Client",
    r"Microsoft\Windows NT\CurrentVersion",
]
SYSTEM_KEYS = ["Select"]
# Files Windows writes when it receives an Autopilot profile
AUTOPILOT_FILES = [
    "Windows/ServiceState/wmansvc/AutopilotDDSZTDFile.json",
    "Windows/Provisioning/Autopilot/AutopilotConfigurationFile.json",
]
# Programs the Absolute (Computrace) BIOS module puts into Windows
ABSOLUTE_FILES = ["rpcnet.exe", "rpcnetp.exe", "rpcnet.dll", "rpcnetp.dll"]


# ---------- registry -> findings (pure functions, tested without hardware) ----------
def finding(kind, strong, title, detail=""):
    return {"kind": kind, "strong": strong, "title": title, "detail": detail}


def _vals(tree, path):
    return ((tree or {}).get(path) or {}).get("values", {})


def _subkeys(tree, path):
    return ((tree or {}).get(path) or {}).get("keys", {})


def _get(values, name):
    """Value names ignore upper/lower case in Windows."""
    for k, v in values.items():
        if k.lower() == name.lower():
            return v
    return None


def _host(url):
    m = re.match(r"https?://([^/:]+)", str(url or ""), re.I)
    return m.group(1) if m else ""


def _org(upn):
    """Only the company part of a sign-in name: the report must not carry a person's address."""
    return str(upn or "").rpartition("@")[2]


def autopilot_from_json(text):
    """Tenant named in an Autopilot profile, or ''."""
    try:
        j = json.loads(text)
    except (TypeError, ValueError):
        return ""
    if not isinstance(j, dict):
        return ""
    return str(j.get("CloudAssignedTenantDomain") or j.get("CloudAssignedTenantId") or "")


def check_software(tree):
    out = []
    diag = _vals(tree, r"Microsoft\Provisioning\Diagnostics\AutoPilot")
    tenant = _get(diag, "CloudAssignedTenantDomain") or _get(diag, "CloudAssignedTenantId")
    cached = autopilot_from_json(_get(_vals(tree, r"Microsoft\Provisioning\AutopilotPolicyCache"), "PolicyJsonCache"))
    if tenant or cached:
        out.append(finding("autopilot", True, "Windows Autopilot profile", f"Registered to {tenant or cached}"))

    for key in _subkeys(tree, r"Microsoft\Enrollments").values():
        v = key["values"]
        provider = str(_get(v, "ProviderID") or "")
        server, org = _host(_get(v, "DiscoveryServiceFullURL")), _org(_get(v, "UPN"))
        # Every Windows has some built-in entries here; a real enrollment names a server, a user or Intune.
        if not (server or org or provider == "MS DM Server"):
            continue
        name = "Microsoft Intune" if provider == "MS DM Server" else provider or "MDM"
        out.append(finding("mdm", False, f"MDM enrollment ({name})", " · ".join(x for x in (org, server) if x)))

    site = _get(_vals(tree, r"Microsoft\SMS\Mobile Client"), "AssignedSiteCode")
    if site:
        out.append(finding("sccm", False, "Company management agent (ConfigMgr / SCCM)", f"Site {site}"))
    return out


def check_system(tree, control_set):
    out = []
    join = f"{control_set}\\Control\\CloudDomainJoin"
    tenants = (_subkeys(tree, join).get("TenantInfo") or {}).get("keys", {})
    names = {tid.lower(): _get(t["values"], "DisplayName") for tid, t in tenants.items()}
    for j in (_subkeys(tree, join).get("JoinInfo") or {}).get("keys", {}).values():
        tid = str(_get(j["values"], "TenantId") or "")
        org = _org(_get(j["values"], "UserEmail"))
        out.append(finding("entra", False, "Joined to a company account (Entra ID / Azure AD)",
                           str(names.get(tid.lower()) or org or tid)))
    domain = _get(_vals(tree, f"{control_set}\\Services\\Tcpip\\Parameters"), "NV Domain")
    if domain:
        out.append(finding("domain", False, "Windows domain name set", str(domain)))
    return out


def windows_name(tree):
    v = _vals(tree, r"Microsoft\Windows NT\CurrentVersion")
    name = str(_get(v, "ProductName") or "Windows")
    build = str(_get(v, "CurrentBuildNumber") or "")
    if build.isdigit() and int(build) >= 22000:      # Windows 11 still calls itself "Windows 10" here
        name = name.replace("Windows 10", "Windows 11")
    return f"{name} (build {build})" if build else name


def decide(findings, windows, problems):
    if any(f["strong"] for f in findings):
        return "locked"
    if findings:
        return "managed"
    # one unread Windows partition is enough to not call it "none"
    return "none" if windows and not problems else "unknown"


# ---------- reading the drive ----------
def find_child(folder, name):
    """Case-insensitive file lookup: Linux cares about upper/lower case, Windows does not."""
    try:
        for entry in os.listdir(folder):
            if entry.lower() == name.lower():
                return os.path.join(folder, entry)
    except OSError:
        pass
    return None


def find_path(root, rel):
    cur = root
    for part in rel.split("/"):
        cur = find_child(cur, part)
        if cur is None:
            return None
    return cur


@contextmanager
def mounted_read_only(dev):
    """Mounts a Windows partition so that it cannot be changed. Yields the folder, or None.

    The partition goes through a read-only loop device, so the kernel itself refuses any write,
    even if the NTFS driver wanted to repair something.
    """
    rc, out, _ = run(["losetup", "--read-only", "--find", "--show", dev])
    loop = out.strip()
    if rc != 0 or not loop:
        yield None
        return
    folder = tempfile.mkdtemp(prefix="pulse-win-")
    os.chmod(folder, 0o755)
    rc = None
    try:
        rc, _, _ = run(["mount", "-t", "ntfs-3g", "-o", "ro,nosuid,nodev,noexec", loop, folder], timeout=40)
        yield folder if rc == 0 else None
    finally:
        # after a timeout the mount may still have happened, so ask instead of trusting rc
        if rc == 0 or os.path.ismount(folder):
            run(["umount", folder], timeout=30)
        run(["losetup", "--detach", loop])
        try:
            os.rmdir(folder)
        except OSError:
            pass


def read_hive(path, keys):
    """Chosen keys of one registry file, or None. Runs as 'nobody', see hive_reader.py."""
    rc, out, _ = run(["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups", "--no-new-privs",
                      sys.executable, READER, path, *keys], timeout=60)
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def check_windows(root):
    """(windows name or None, findings, problem or None) for one mounted partition."""
    config = find_path(root, "Windows/System32/config")
    if not config:
        return None, [], None                       # a recovery or data partition
    found = []
    soft = find_child(config, "SOFTWARE")
    software = read_hive(soft, SOFTWARE_KEYS) if soft else None
    if software:
        found += check_software(software)

    sysfile = find_child(config, "SYSTEM")
    system = None
    select = read_hive(sysfile, SYSTEM_KEYS) if sysfile else None
    if select:
        current = _get(_vals(select, "Select"), "Current")
        cs = f"ControlSet{current if isinstance(current, int) else 1:03d}"
        system = read_hive(sysfile, [f"{cs}\\Control\\CloudDomainJoin", f"{cs}\\Services\\Tcpip\\Parameters"])
        if system:
            found += check_system(system, cs)

    if not any(f["kind"] == "autopilot" for f in found):
        for rel in AUTOPILOT_FILES:
            f = find_path(root, rel)
            if not f:
                continue
            try:
                with open(f, encoding="utf-8-sig", errors="replace") as fh:
                    tenant = autopilot_from_json(fh.read(1_000_000))
            except OSError:
                continue
            if tenant:
                found.append(finding("autopilot", True, "Windows Autopilot profile", f"Registered to {tenant}"))
                break

    sys32 = find_path(root, "Windows/System32")
    agents = [n for n in ABSOLUTE_FILES if find_child(sys32, n)]
    if agents:
        found.append(finding("absolute", True, "Absolute / Computrace anti-theft agent", ", ".join(agents)))

    problem = None if software and system else "Windows was found, but its registry could not be read completely."
    return windows_name(software), found, problem


def partitions():
    """Partitions of the unit's own drives (never the Pulse stick or other USB drives)."""
    out = []
    for d in list_disks():
        if d.get("tran") == "usb":
            continue
        _, txt, _ = run(["lsblk", "-J", "-p", "-o", "NAME,FSTYPE,TYPE", f"/dev/{d['name']}"])
        try:
            devs = json.loads(txt or "{}").get("blockdevices", [])
        except ValueError:
            continue
        for disk in devs:
            out += [c for c in disk.get("children") or [disk]]
    return out


def wpbt():
    """The firmware table that lets a BIOS start a program inside Windows. Absolute uses it, but so do
    some makers' own update tools, so it is only a note."""
    path = "/sys/firmware/acpi/tables/WPBT"
    if not exists(path):
        return None
    try:
        with open(p(path), "rb") as f:
            header = f.read(24)
    except OSError:
        return ""
    return re.sub(r"[^ -~]", "", header[10:24].decode("ascii", "replace")).strip()


def parse_bios_passwords(text):
    """'dmidecode -t 24' -> {'admin': True/False/None, 'power_on': ...}. None = the BIOS does not say."""
    def state(label):
        m = re.search(rf"{label} Password Status:\s*(\w+)", text or "")
        return {"Enabled": True, "Disabled": False}.get(m.group(1)) if m else None
    return {"admin": state("Administrator"), "power_on": state("Power-On")}


def bios():
    """BIOS setup password and the Absolute switch, as far as the BIOS tells Linux.

    Dell and Lenovo have their own interface, which is more reliable than the general table.
    """
    out = {**parse_bios_passwords(run(["dmidecode", "-t", "24"])[1]), "absolute": ""}
    base = "/sys/class/firmware-attributes"
    for maker, admin, attr in (("dell-wmi-sysman", "Admin", "Absolute"),
                               ("thinklmi", "Admin", "AbsolutePersistenceModuleActivation")):
        enabled = read(f"{base}/{maker}/authentication/{admin}/is_enabled")
        if enabled in ("0", "1"):
            out["admin"] = enabled == "1"
        out["absolute"] = out["absolute"] or read(f"{base}/{maker}/attributes/{attr}/current_value", "") or ""
    return out


def tag(state, label):
    """state: bad (lock), warn (look at it), ok (checked, nothing seen), unknown (could not be checked)"""
    return {"state": state, "label": label}


def make_tags(d):
    """Short labels for the technician. 'No signs found' is as far as the drive can go: never 'no lock'."""
    checked = bool(d["windows"]) and not d["problems"]
    out = []

    def about(kinds, name):
        hits = [f for f in d["findings"] if f["kind"] in kinds]
        if hits:
            company = next((f["detail"].split(" · ")[0].removeprefix("Registered to ") for f in hits if f["detail"]), "")
            out.append(tag("bad" if any(f["strong"] for f in hits) else "warn", f"{name} found" + (f": {company}" if company else "")))
        else:
            out.append(tag("ok", f"No {name} signs found") if checked else tag("unknown", f"{name}: could not check"))

    about(("mdm", "sccm"), "MDM")
    about(("autopilot",), "Autopilot")
    about(("entra", "domain"), "Company account")
    if any(f["kind"] == "absolute" for f in d["findings"]):
        out.append(tag("bad", "Absolute anti-theft found"))
    elif checked:
        out.append(tag("ok", "No Absolute agent found"))
    if d["bitlocker"]:
        out.append(tag("warn", "BitLocker on"))
    elif d["drive"]:
        out.append(tag("ok", "BitLocker off"))
    if not d["drive"]:
        out.append(tag("unknown", "No drive found"))
    elif not d["windows"] and not d["bitlocker"] and not d["unreadable"]:
        out.append(tag("unknown", "No Windows on the drive"))
    if d["bios"]["admin"] is not None or d["bios"]["power_on"] is not None:
        is_set = d["bios"]["admin"] or d["bios"]["power_on"]
        out.append(tag("warn", "BIOS password set") if is_set else tag("ok", "No BIOS password"))
    return out


SETUP_CHECK = ("Install Windows 11 Pro, connect to the internet during setup, and look at the sign-in page. "
               "A company name or 'work account only' means locked. Setup for personal use means it is free.")


def next_step(d):
    """What the technician should do now: {title, steps}."""
    release = "Ask the seller or the company to remove this unit from their Intune, Autopilot and Absolute lists. Give them the serial number."
    if d["verdict"] == "locked":
        title, steps = "Set this unit aside", ["Do not sell it yet. Wiping the drive does not remove this lock.", release,
                                               "When they confirm, check again: " + SETUP_CHECK]
    elif d["verdict"] == "managed":
        title, steps = "Ask the seller before you go on", [release, "Then make sure: " + SETUP_CHECK]
    elif not d["drive"]:
        title, steps = "Find the drive first", ["Open the Storage test. It says why no drive can be seen.", "Then press Check again here."]
    elif d["bitlocker"]:
        title, steps = "Check it in Windows setup", ["The drive is encrypted with BitLocker, so nobody can read it without the key. That is not a lock on the unit itself.",
                                                      "If you do not need the data, reinstall Windows. That removes BitLocker.", SETUP_CHECK]
    elif d["unreadable"]:
        title, steps = "Check it in Windows setup", ["Windows on this drive could not be read completely, so the result is not certain.", SETUP_CHECK]
    elif not d["windows"]:
        title, steps = "Check it in Windows setup", ["The drive has no Windows, so there is nothing to read here.", SETUP_CHECK]
    else:
        title, steps = "Looks good. One last check before selling", ["Nothing on the unit points to a company.",
                                                                    "Microsoft keeps its own online list that only Windows can ask. " + SETUP_CHECK]
    if d["bios"]["admin"] or d["bios"]["power_on"]:
        steps.append("A BIOS password is set. Ask the seller for it, because only they can remove it.")
    return {"title": title, "steps": steps}


def collect():
    findings, windows, problems, notes = [], [], [], []
    encrypted = unreadable = False
    parts = partitions()
    for part in parts:
        fs = (part.get("fstype") or "").lower()
        if fs == "bitlocker":
            encrypted = True
            problems.append("The drive is encrypted with BitLocker, so its Windows cannot be read.")
        elif fs == "ntfs":
            with mounted_read_only(part["name"]) as root:
                if root is None:
                    unreadable = True
                    problems.append("A Windows partition could not be opened.")
                    continue
                name, found, problem = check_windows(root)
                if name:
                    windows.append(name)
                findings += [f for f in found if f not in findings]
                if problem:
                    unreadable = True
                    problems.append(problem)
    if not parts:
        problems.append("No internal drive was found.")
    elif not windows and not problems:
        problems.append("No Windows on the drive (wiped or new), so there is nothing to read.")

    vendor = wpbt()
    if vendor is not None:
        notes.append("The BIOS can start its own program in Windows (WPBT table" + (f", {vendor}" if vendor else "") +
                     "). Look in the BIOS setup under Security for Absolute / Computrace.")
    data = {"verdict": decide(findings, windows, problems), "findings": findings, "windows": windows,
            "problems": problems, "notes": notes, "bios": bios(), "drive": bool(parts), "bitlocker": encrypted, "unreadable": unreadable}
    return {**data, "tags": make_tags(data), "next": next_step(data)}
