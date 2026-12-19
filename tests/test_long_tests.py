"""Tests for the long tests: RAM (memtester), CPU stress, drive self-test and surface scan.

The parsers are fed sample tool output. The jobs themselves run against fakes:
a fake sensor tree in /sys, and a plain file standing in for a drive.
"""
import os

import pytest

from backend import jobs
from backend.probes import cpu_stress, disk_tests, memtest

# ---------------- RAM ----------------


def test_memtester_lines_are_parsed_despite_the_spinner():
    # copied from real memtester 4.6 output
    bs = "\b" * 11
    spin = f"  Stuck Address       :           {bs}setting   0{bs}testing   0{bs}           {bs}ok"
    assert memtest.parse_line(spin) == ("test", "Stuck Address", True)
    spin = "  Random Value        :  \b\\\b|\b/\b-\b \bok"
    assert memtest.parse_line(spin) == ("test", "Random Value", True)
    assert memtest.parse_line("Loop 2/3:") == ("pass", 2)
    assert memtest.parse_line("FAILURE: 0x0000 != 0x0010 at offset 0x1234.")[0] == "fail"
    assert memtest.parse_line("want 100MB (104857600 bytes)") is None
    assert memtest.parse_line("got  100MB (104857600 bytes), trying mlock ...locked.") is None


def test_ram_size_always_leaves_memory_for_linux():
    assert memtest.plan_size_mb("quick", 8000) == 1024
    assert memtest.plan_size_mb("full", 8000) == 7200          # 90%
    assert memtest.plan_size_mb("full", 2000) == 1488          # free minus 512 MB
    assert memtest.plan_size_mb("full", 300) == 0


def test_ram_test_uses_one_worker_per_core():
    assert memtest.workers_for(1024, 4) == 4
    assert memtest.workers_for(100, 8) == 1      # small sizes stay in one process
    assert memtest.workers_for(64000, 64) == 16


# ---------------- CPU ----------------


def sample(t, temp, throttle=0, fans=(), crit=None, freq=2400):
    return {"t": t, "temp_c": temp, "crit_c": crit, "fans_rpm": list(fans), "freq_mhz": freq, "throttle": throttle}


def test_cpu_cool_and_clean_is_good():
    r = cpu_stress.judge([sample(0, 45, fans=[2000]), sample(2, 78, fans=[4200])], 0, True)
    assert r["verdict"] == "good" and r["max_temp_c"] == 78 and r["max_fan_rpm"] == 4200


def test_cpu_hot_or_throttling_is_warn():
    assert cpu_stress.judge([sample(0, 50), sample(2, 96)], 0, False)["verdict"] == "warn"
    r = cpu_stress.judge([sample(0, 50, throttle=0), sample(2, 85, throttle=12)], 0, False)
    assert r["verdict"] == "warn" and r["throttle_events"] == 12


def test_cpu_dead_fan_is_warn():
    r = cpu_stress.judge([sample(0, 50, fans=[0]), sample(2, 80, fans=[0])], 0, True)
    assert r["verdict"] == "warn" and "fan" in r["reasons"][0]


def test_cpu_errors_or_overheat_is_bad():
    assert cpu_stress.judge([sample(0, 50), sample(2, 80)], 2, False)["verdict"] == "bad"
    assert cpu_stress.judge([sample(0, 50, crit=90), sample(2, 91, crit=90)], 0, False)["verdict"] == "bad"


def test_cpu_sensors_from_sysfs(sysroot):
    sysroot({
        "/sys/class/hwmon/hwmon0/name": "acpitz",
        "/sys/class/hwmon/hwmon1/name": "coretemp",
        "/sys/class/hwmon/hwmon1/temp1_input": "61000",
        "/sys/class/hwmon/hwmon1/temp2_input": "64500",
        "/sys/class/hwmon/hwmon1/temp2_crit": "100000",
        "/sys/class/hwmon/hwmon2/name": "thinkpad",
        "/sys/class/hwmon/hwmon2/fan1_input": "3100",
        "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq": "2000000",
        "/sys/devices/system/cpu/cpu1/cpufreq/scaling_cur_freq": "3000000",
        "/sys/devices/system/cpu/cpu0/thermal_throttle/core_throttle_count": "4",
    })
    s = cpu_stress.read_sensors()
    assert s == {"temp_c": 64.5, "crit_c": 100, "fans_rpm": [3100], "freq_mhz": 2500, "throttle": 4}


# ---------------- drive self-test ----------------


def test_selftest_ata_running_and_done():
    running = {"ata_smart_data": {"self_test": {"status": {"value": 249, "remaining_percent": 90},
                                                 "polling_minutes": {"short": 2}}}}
    st = disk_tests.parse_selftest(running)
    assert st["running"] and st["progress"] == 10 and st["minutes"] == 2
    done = {"ata_smart_data": {"self_test": {"status": {"value": 0, "passed": True}}},
            "ata_smart_self_test_log": {"standard": {"table": [
                {"status": {"passed": False, "string": "Completed: read failure"}, "lifetime_hours": 9000}]}}}
    st = disk_tests.parse_selftest(done)
    assert not st["running"] and st["last"]["passed"] is False and "read failure" in st["last"]["text"]


def test_selftest_nvme():
    j = {"nvme_self_test_log": {"current_self_test_operation": {"value": 1},
                                "current_self_test_completion_percent": 40}}
    assert disk_tests.parse_selftest(j)["running"] is True
    j = {"nvme_self_test_log": {"current_self_test_operation": {"value": 0}, "table": [
        {"self_test_result": {"value": 0, "string": "Completed without error"}, "power_on_hours": 100}]}}
    st = disk_tests.parse_selftest(j)
    assert not st["running"] and st["last"]["passed"] is True


# ---------------- surface scan ----------------


def test_scan_plan():
    mb = 1024 * 1024
    assert len(disk_tests.scan_plan(40 * mb, "full")) == 10
    quick = disk_tests.scan_plan(1000 * 1000 * mb, "quick")
    assert len(quick) == 512 and quick[0] == 0 and quick[-1] > 990 * 1000 * mb


@pytest.fixture
def fake_drive(tmp_path, monkeypatch):
    """A 20 MB file plays the drive. `bad` holds byte offsets that fail to read."""
    f = tmp_path / "disk.img"
    f.write_bytes(os.urandom(20 * 1024 * 1024))
    bad = set()
    real_pread = os.pread

    def pread(fd, n, off):
        if any(off <= b < off + n for b in bad):
            raise OSError(5, "Input/output error")
        return real_pread(fd, n, off)

    monkeypatch.setattr(disk_tests, "_allowed", lambda dev: dev == "fake0")
    monkeypatch.setattr(disk_tests, "_dev_path", lambda dev: str(f))
    monkeypatch.setattr(disk_tests, "_size_bytes", lambda dev: f.stat().st_size)
    monkeypatch.setattr(disk_tests.os, "pread", pread)
    return bad


def test_scan_healthy_drive(fake_drive):
    s = jobs.wait(jobs.start("scan", "fake0", mode="full"))
    assert s["status"] == "done"
    r = s["result"]
    assert r["verdict"] == "good" and r["complete"] and r["bad_count"] == 0


def test_scan_finds_the_bad_sector(fake_drive):
    fake_drive.add(9 * 1024 * 1024 + 8192)  # inside the 3rd chunk, 3rd sector
    r = jobs.wait(jobs.start("scan", "fake0", mode="full"))["result"]
    assert r["verdict"] == "bad" and r["bad_sectors"] == [(9 * 1024 * 1024 + 8192) // 512]


def test_scan_refuses_the_boot_stick_or_unknown_drives(fake_drive):
    s = jobs.wait(jobs.start("scan", "sda", mode="quick"))
    assert s["status"] == "error" and "not an internal drive" in s["message"]


def test_same_test_cannot_run_twice_on_one_drive(fake_drive, monkeypatch):
    import threading
    gate = threading.Event()
    monkeypatch.setitem(jobs.RUNNERS, "slow", lambda job, target: gate.wait(5) and {"verdict": "good"})
    j = jobs.start("slow", "fake0")
    with pytest.raises(RuntimeError):
        jobs.start("slow", "fake0")
    gate.set()
    assert jobs.wait(j)["status"] == "done"
