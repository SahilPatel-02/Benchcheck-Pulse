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
    assert locks.decide([locks.finding("entra", False, "y")], ["W"], ["p"]) == "managed"
    assert locks.decide([weak], ["W"], ["p"]) == "unknown" and locks.decide([weak], ["W"], []) == "account"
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
    assert tags["Autopilot lock: contoso.com"] == "bad" and tags["Managed Windows (MDM): contoso.com"] == "warn"
    assert d["verdict"] == "locked" and "Do not sell" in step["steps"][0]


WPJ = r"Software\Microsoft\Windows NT\CurrentVersion\WorkplaceJoin"
INTUNE = {"ProviderID": "MS DM Server", "UPN": "sam@college.edu", "DiscoveryServiceFullURL": "https://enrollment.manage.microsoft.com/x"}


def test_a_college_account_on_a_personal_laptop_is_not_a_lock():
    found = locks.check_accounts({WPJ: key(None, JoinInfo=key(None, t=key({"UserEmail": "sam@college.edu", "TenantId": "abc"})))}, WPJ)
    assert found[0]["kind"] == "account" and found[0]["detail"] == "college.edu" and "sam" not in str(found)
    d, tags, step = _data(findings=found)
    assert d["verdict"] == "account" and "Not locked" in step["title"]
    assert tags["School or work account: college.edu"] == "info" and "bad" not in tags.values() and "warn" not in tags.values()
    # the college may also manage this Windows through that account: still not a lock on the unit
    d, tags, step = _data(findings=found + locks.check_software({ENR: key(None, g=key(INTUNE))}))
    assert d["verdict"] == "account" and tags["Managed Windows (MDM): college.edu"] == "warn" and "Not locked" in step["title"]


def test_windows_set_up_with_a_college_account_is_managed_not_locked():
    d, tags, step = _data(findings=[locks.finding("entra", False, "x", "College")])
    assert d["verdict"] == "managed" and tags["Windows joined to: College"] == "warn"
    assert "not in the unit itself" in step["steps"][0]


def test_an_all_zero_tenant_is_not_autopilot():
    zero = "00000000-0000-0000-0000-000000000000"
    assert locks.check_software({DIAG: key({"CloudAssignedTenantId": zero, "CloudAssignedTenantDomain": ""})}) == []
    assert locks.autopilot_from_json(json.dumps({"CloudAssignedTenantId": zero})) == ""


def test_autopilot_marked_as_off_is_only_a_possible_lock():
    f = locks.check_software({DIAG: key({"CloudAssignedTenantDomain": "contoso.com", "IsAutopilotDisabled": 1})})
    d, tags, _ = _data(findings=f)
    assert d["verdict"] == "possible" and tags["Old Autopilot entry: contoso.com"] == "warn"


def test_a_home_network_name_is_not_a_company_domain():
    tree = {r"CS\Services\Tcpip\Parameters": key({"NV Domain": "home.lan"}), r"CS\Services\Netlogon": key({"Start": 3})}
    assert locks.check_system(tree, "CS") == []
    tree[r"CS\Services\Netlogon"] = key({"Start": 2})
    assert locks.check_system(tree, "CS")[0]["kind"] == "domain"


def test_absolute_starter_file_alone_is_only_a_possible_lock(tmp_path, monkeypatch):
    sys32 = tmp_path / "Windows" / "System32"
    (sys32 / "config").mkdir(parents=True)
    (tmp_path / "Users" / "Sam").mkdir(parents=True)
    for f in ("config/SOFTWARE", "config/SYSTEM", "rpcnetp.exe"):
        (sys32 / f).write_text("")
    (tmp_path / "Users" / "Sam" / "NTUSER.DAT").write_text("")
    account = {WPJ: key(None, JoinInfo=key(None, t=key({"UserEmail": "sam@college.edu"})))}
    monkeypatch.setattr(locks, "read_hive", lambda path, keys: account if path.endswith("NTUSER.DAT") else {"Select": key({"Current": 1})})
    _, found, _ = locks.check_windows(str(tmp_path))
    assert [f["kind"] for f in found] == ["account", "absolute_trace"] and locks.decide(found, ["W"], []) == "possible"
    (sys32 / "rpcnet.exe").write_text("")
    assert locks.decide(locks.check_windows(str(tmp_path))[1], ["W"], []) == "locked"
