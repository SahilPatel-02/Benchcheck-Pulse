"""Company-lock check. The registry is given as plain dictionaries, so no Windows drive is needed."""
import json

from backend.probes import locks


def key(values=None, **keys):
    return {"values": values or {}, "keys": keys}


ENR = r"Microsoft\Enrollments"
DIAG = r"Microsoft\Provisioning\Diagnostics\AutoPilot"


def test_clean_windows_has_no_findings():
    # what a home PC has: built-in enrollment entries, and an Autopilot key with a blank tenant
    tree = {ENR: key(None, a=key({"EnrollmentType": 0, "ProviderID": "WMI_Bridge_Server"}), Status=key(), Context=key()),
            DIAG: key({"CloudAssignedTenantDomain": "", "IsAutopilotDisabled": 1})}
    assert locks.check_software(tree) == []
    assert locks.check_software({}) == []


def test_autopilot_tenant_is_a_strong_sign():
    f = locks.check_software({DIAG: key({"cloudassignedtenantdomain": "contoso.onmicrosoft.com"})})
    assert f[0]["kind"] == "autopilot" and f[0]["strong"] and "contoso" in f[0]["detail"]


def test_autopilot_from_the_cached_policy():
    cache = {r"Microsoft\Provisioning\AutopilotPolicyCache":
             key({"PolicyJsonCache": json.dumps({"CloudAssignedTenantDomain": "contoso.com"})})}
    assert locks.check_software(cache)[0]["strong"]
    assert locks.autopilot_from_json("not json") == "" and locks.autopilot_from_json("[]") == ""


def test_intune_enrollment_names_the_company_but_not_the_person():
    f = locks.check_software({ENR: key(None, g=key({
        "ProviderID": "MS DM Server", "UPN": "jane.doe@contoso.com",
        "DiscoveryServiceFullURL": "https://enrollment.manage.microsoft.com/enrollmentserver/discovery.svc"}))})
    assert len(f) == 1 and not f[0]["strong"]
    assert "Intune" in f[0]["title"] and "contoso.com" in f[0]["detail"] and "jane" not in str(f)


def test_entra_and_domain_join():
    tree = {r"ControlSet001\Control\CloudDomainJoin": key(
                None, JoinInfo=key(None, T=key({"TenantId": "ABC", "UserEmail": "x@contoso.com"})),
                TenantInfo=key(None, abc=key({"DisplayName": "Contoso Ltd"}))),
            r"ControlSet001\Services\Tcpip\Parameters": key({"NV Domain": "corp.contoso.com"})}
    assert [(f["kind"], f["detail"]) for f in locks.check_system(tree, "ControlSet001")] == [
        ("entra", "Contoso Ltd"), ("domain", "corp.contoso.com")]


def test_verdict_is_never_none_when_something_could_not_be_read():
    strong, weak = locks.finding("a", True, "x"), locks.finding("b", False, "y")
    assert locks.decide([weak, strong], ["W"], []) == "locked"
    assert locks.decide([weak], ["W"], ["p"]) == "managed"
    assert locks.decide([], ["W"], []) == "none"
    assert locks.decide([], ["W"], ["BitLocker"]) == "unknown"
    assert locks.decide([], [], []) == "unknown"


def _parts(monkeypatch, parts):
    monkeypatch.setattr(locks, "partitions", lambda: parts)


def test_wiped_and_bitlocker_drives_say_could_not_check(sysroot, monkeypatch):
    sysroot({})
    _parts(monkeypatch, [{"name": "/dev/sda1", "fstype": None}])
    r = locks.collect()
    assert r["verdict"] == "unknown" and "wiped" in r["problems"][0]
    _parts(monkeypatch, [{"name": "/dev/sda3", "fstype": "BitLocker"}])
    r = locks.collect()
    assert r["verdict"] == "unknown" and "BitLocker" in r["problems"][0]


def test_wpbt_is_only_a_note(sysroot, monkeypatch):
    sysroot({"/sys/firmware/acpi/tables/WPBT": "WPBT" + "\x01" * 6 + "ACME  " + "TOOL    "})
    _parts(monkeypatch, [])
    r = locks.collect()
    assert r["verdict"] == "unknown" and "ACME" in r["notes"][0]


def test_usb_drives_are_skipped(monkeypatch):
    monkeypatch.setattr(locks, "list_disks", lambda: [{"name": "sdb", "tran": "usb"}])
    assert locks.partitions() == []


def test_windows_11_is_named_correctly():
    v = {r"Microsoft\Windows NT\CurrentVersion": key({"ProductName": "Windows 10 Pro", "CurrentBuildNumber": "22631"})}
    assert locks.windows_name(v) == "Windows 11 Pro (build 22631)"


def test_locks_api_and_report(sysroot, tmp_path, monkeypatch):
    import pytest
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from backend import app as app_module, report, util
    sysroot({})
    monkeypatch.setattr(util.shutil, "which", lambda _c: None)
    monkeypatch.setattr(report, "find_target", lambda: {"dir": str(tmp_path / "R"), "where": "t", "persistent": True})
    app_module._cache.clear()
    with TestClient(app_module.app) as c:
        assert c.get("/api/locks").json()["verdict"] == "unknown"
        saved = c.post("/api/report", json={"results": {}, "grade": {}}).json()["file"]
    app_module._cache.clear()
    assert "COULD NOT CHECK" in (tmp_path / "R" / saved).read_text(encoding="utf-8")


def test_bios_passwords(sysroot):
    text = "Hardware Security\n\tPower-On Password Status: Disabled\n\tAdministrator Password Status: Enabled\n"
    assert locks.parse_bios_passwords(text) == {"admin": True, "power_on": False}
    assert locks.parse_bios_passwords("Administrator Password Status: Unknown") == {"admin": None, "power_on": None}
    base = "/sys/class/firmware-attributes/dell-wmi-sysman"
    sysroot({f"{base}/authentication/Admin/is_enabled": "0", f"{base}/attributes/Absolute/current_value": "PermanentlyDisabled"})
    assert locks.bios()["admin"] is False and locks.bios()["absolute"] == "PermanentlyDisabled"


def _data(**kw):
    d = {"findings": [], "windows": ["Windows 11 Pro"], "problems": [], "drive": True, "bitlocker": False, "unreadable": False,
         "bios": {"admin": None, "power_on": None, "absolute": ""}, **kw}
    d["verdict"] = locks.decide(d["findings"], d["windows"], d["problems"])
    return d, {t["label"]: t["state"] for t in locks.make_tags(d)}, locks.next_step(d)


def test_tags_and_next_step_for_a_clean_windows():
    _, tags, step = _data(bios={"admin": True, "power_on": False, "absolute": ""})
    assert tags["No MDM signs found"] == tags["No Autopilot signs found"] == tags["BitLocker off"] == "ok"
    assert tags["BIOS password set"] == "warn"
    assert "Looks good" in step["title"] and "BIOS password" in step["steps"][-1]


def test_unread_drives_never_get_a_no_signs_tag():
    for kw in ({"bitlocker": True}, {}, {"drive": False}, {"unreadable": True}):
        _, tags, step = _data(windows=[], problems=["x"], **kw)
        assert tags["MDM: could not check"] == "unknown" and not any("signs found" in t for t in tags)
        assert step["steps"]
    # Windows was read, but another partition was not: still not a clean result
    _, tags, _ = _data(problems=["x"], bitlocker=True)
    assert tags["BitLocker on"] == "warn" and tags["Autopilot: could not check"] == "unknown"


def test_lock_tags_name_the_company():
    found = [locks.finding("autopilot", True, "Windows Autopilot profile", "Registered to contoso.com"),
             locks.finding("mdm", False, "MDM enrollment (Microsoft Intune)", "contoso.com · enrollment.example")]
    d, tags, step = _data(findings=found)
    assert tags["Autopilot found: contoso.com"] == "bad" and tags["MDM found: contoso.com"] == "warn"
    assert d["verdict"] == "locked" and "Do not sell" in step["steps"][0]
