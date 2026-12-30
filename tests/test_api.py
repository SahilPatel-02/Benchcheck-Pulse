"""API tests: call the backend's HTTP endpoints the way the dashboard does.

No real hardware is needed. The `fake_unit` fixture builds a pretend Panasonic
CF-33 out of fake /sys and /proc files, and hides every external tool
(dmidecode, smartctl, lsblk, ...) so the probes fall back to "not installed".

Run only these tests:  python -m pytest tests/test_api.py -v
"""
import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("httpx")  # TestClient needs it

from fastapi.testclient import TestClient  # noqa: E402

from backend import app as app_module, report, util  # noqa: E402

DMI = "/sys/class/dmi/id"
PS = "/sys/class/power_supply"


@pytest.fixture
def fake_unit(sysroot, monkeypatch):
    sysroot({
        f"{DMI}/sys_vendor": "Panasonic Corporation",
        f"{DMI}/product_name": "CF-33LEPAZT3",
        f"{DMI}/product_serial": "1AKSA0001",
        f"{DMI}/bios_version": "V3.00L12",
        f"{DMI}/chassis_type": "32",
        "/proc/cpuinfo": "processor\t: 0\nmodel name\t: Intel(R) Core(TM) i5-7300U CPU @ 2.60GHz\n",
        "/proc/meminfo": "MemTotal:       16303412 kB\n",
        f"{PS}/BAT0/type": "Battery", f"{PS}/BAT0/present": "1", f"{PS}/BAT0/status": "Full",
        f"{PS}/BAT0/energy_full_design": "43000000", f"{PS}/BAT0/energy_full": "38700000",
        f"{PS}/BAT0/energy_now": "38700000", f"{PS}/BAT0/capacity": "100",
        f"{PS}/AC/type": "Mains", f"{PS}/AC/online": "1",
    })
    # Pretend no command-line tools are installed, so nothing real is run.
    monkeypatch.setattr(util.shutil, "which", lambda _cmd: None)
    app_module._cache.clear()
    with TestClient(app_module.app) as client:  # "with" runs the startup hook
        yield client
    app_module._cache.clear()


def test_dashboard_page_is_served(fake_unit):
    r = fake_unit.get("/")
    assert r.status_code == 200
    assert "<html" in r.text.lower()


def test_summary_identifies_the_unit(fake_unit):
    r = fake_unit.get("/api/summary")
    assert r.status_code == 200
    s = r.json()
    assert s["system"]["dmi"]["product_name"] == "CF-33LEPAZT3"
    assert s["system"]["dmi"]["chassis_name"] == "Detachable"
    assert s["profile"]["id"] == "cf-33"  # matched profiles/cf-33.yaml
    assert [p["name"] for p in s["battery"]["packs"]] == ["BAT0"]


def test_battery_endpoint(fake_unit):
    b = fake_unit.get("/api/battery").json()
    assert b["ac_online"] is True
    assert b["packs"][0]["health_pct"] == 90


def test_storage_without_smartctl_is_empty_not_an_error(fake_unit):
    r = fake_unit.get("/api/storage")
    assert r.status_code == 200
    assert r.json()["drives"] == [] and r.json()["hint"]       # no drives, but it says why


def test_unknown_radio_and_power_actions_are_rejected(fake_unit):
    assert fake_unit.get("/api/radios/laser").status_code == 404
    # Only poweroff/reboot are allowed; never call those in a test.
    assert fake_unit.post("/api/power/format-disk").status_code == 404


def test_ports_answer_even_with_nothing_to_find(fake_unit):
    r = fake_unit.get("/api/ports")
    assert r.status_code == 200 and isinstance(r.json()["ports"], list)


def test_troubleshooting_checks_and_unknown_action(fake_unit):
    checks = fake_unit.get("/api/doctor").json()["checks"]
    assert checks and all(c["status"] in ("ok", "warn", "bad") for c in checks)
    assert fake_unit.post("/api/doctor/action", json={"name": "format-disk"}).status_code == 404

def test_save_report(fake_unit, tmp_path, monkeypatch):
    monkeypatch.setattr(report, "find_target",
                        lambda: {"dir": str(tmp_path / "REPORTS"), "where": "test", "persistent": True})
    payload = {"results": {"keyboard": {"status": "pass", "summary": "86/86 keys", "label": "Keyboard"}},
               "grade": {"overall": "A", "screen": "A", "defects": [], "notes": ""}}
    r = fake_unit.post("/api/report", json=payload)
    assert r.status_code == 200
    saved = r.json()["file"]
    assert saved.startswith("CF-33LEPAZT3_1AKSA0001/CF-33LEPAZT3_1AKSA0001_")
    assert (tmp_path / "REPORTS" / saved).exists()


def test_long_tests_api(fake_unit):
    # memtester / stress-ng are "not installed" here, so the jobs finish at once with a clear message.
    r = fake_unit.post("/api/jobs/memory", json={"mode": "quick"})
    assert r.status_code == 200
    job_id = r.json()["id"]
    from backend import jobs
    jobs.wait(jobs.get(job_id))
    s = fake_unit.get(f"/api/jobs/{job_id}").json()
    assert s["status"] == "done" and "not installed" in s["result"]["error"]
    assert fake_unit.post("/api/jobs/format").status_code == 404
    assert fake_unit.post("/api/jobs/cpu", json={"colour": "red"}).status_code == 400
    assert fake_unit.get("/api/jobs/nope").status_code == 404
    assert any(j["id"] == job_id for j in fake_unit.get("/api/jobs").json())


def test_camera_details_can_be_saved(fake_unit, tmp_path, monkeypatch):
    monkeypatch.setattr(report, "find_target", lambda: {"dir": str(tmp_path / "out"), "where": "test", "persistent": True})
    r = fake_unit.post("/api/cameras/details").json()
    assert (tmp_path / "out" / r["file"]).exists()
