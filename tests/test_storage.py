from backend.probes.storage import parse_smart


def ata(passed=True, realloc=0, pending=0, uncorr=0):
    return {
        "model_name": "SAMSUNG MZ7LN256", "serial_number": "S1", "user_capacity": {"bytes": 256060514304},
        "smart_status": {"passed": passed}, "power_on_time": {"hours": 8123}, "power_cycle_count": 900,
        "ata_smart_attributes": {"table": [
            {"id": 5, "raw": {"value": realloc}}, {"id": 197, "raw": {"value": pending}}, {"id": 198, "raw": {"value": uncorr}},
        ]},
    }


def test_ata_good():
    d = parse_smart(ata())
    assert d["verdict"] == "good" and d["capacity_gb"] == 256 and d["power_on_hours"] == 8123


def test_ata_reallocated_is_warn():
    assert parse_smart(ata(realloc=8))["verdict"] == "warn"


def test_ata_failed_or_uncorrectable_is_bad():
    assert parse_smart(ata(passed=False))["verdict"] == "bad"
    assert parse_smart(ata(uncorr=2))["verdict"] == "bad"


def test_nvme_wear():
    j = {"model_name": "NVMe", "smart_status": {"passed": True},
         "nvme_smart_health_information_log": {"percentage_used": 85, "media_errors": 0}}
    d = parse_smart(j)
    assert d["nvme_used_pct"] == 85 and d["verdict"] == "warn" and d["reallocated"] is None


def test_no_smart_status_is_unknown():
    assert parse_smart({"model_name": "USB bridge"})["verdict"] == "unknown"


# ---- failing drives, missing drives ----
def test_exit_status_flags_make_a_drive_bad_even_without_smart_status():
    d = parse_smart({"model_name": "OLD HDD", "smartctl": {"exit_status": 8}})
    assert d["verdict"] == "bad" and "FAILING" in d["reasons"][0]


def test_attribute_past_its_limit_is_bad_and_named():
    j = ata()
    j["ata_smart_attributes"]["table"].append({"id": 10, "name": "Spin_Retry_Count", "when_failed": "now", "raw": {"value": 3}})
    d = parse_smart(j)
    assert d["verdict"] == "bad" and "Spin_Retry_Count" in " ".join(d["reasons"])


def test_error_log_and_old_selftest_failures_warn():
    j = ata()
    j["smartctl"] = {"exit_status": 64 | 128}
    d = parse_smart(j)
    assert d["verdict"] == "warn" and len(d["reasons"]) == 2


def test_clean_drive_has_no_reasons():
    assert parse_smart(ata())["reasons"] == []


def test_capacity_is_shown_as_sold():
    from backend.probes.storage import fmt_gb
    assert (fmt_gb(512), fmt_gb(1000), fmt_gb(240), fmt_gb(0)) == ("512 GB", "1 TB", "240 GB", "")


def test_kernel_log_io_errors_are_found_for_the_right_drive():
    from backend.probes.storage import kernel_io_errors
    log = ("[   12.3] ata1.00: exception Emask 0x0 SAct 0x0 SErr 0x0 action 0x0\n"
           "[  14.1] blk_update_request: I/O error, dev sda, sector 123\n"
           "[  15.0] blk_update_request: I/O error, dev sdb, sector 9\n[  16] sda: all fine\n")
    assert len(kernel_io_errors(log, "sda")) == 1 and "sector 123" in kernel_io_errors(log, "sda")[0]
    assert kernel_io_errors(log, "nvme0n1") == []


def test_a_drive_that_does_not_answer_is_a_warning_not_a_missing_drive(monkeypatch):
    from backend.probes import storage
    monkeypatch.setattr(storage, "run", lambda cmd, timeout=15: (None, "", "timed out"))
    info = storage.probe_drive({"name": "sda", "model": "WDC WD5000", "size": "500107862016", "tran": "sata"}, "")
    assert info["verdict"] == "warn" and "did not answer" in info["error"]
    assert info["device"] == "sda" and info["size"] == "500 GB" and info["model"] == "WDC WD5000"


def test_no_drive_hint_names_raid_mode():
    from backend.probes.storage import no_drive_hint
    assert "AHCI" in no_drive_hint(["RAID bus controller [0104]: Intel Corporation Volume Management Device"])
    assert "no storage controller" in no_drive_hint([]).lower()


def test_drive_hidden_by_raid_mode_is_named_from_the_kernel_log():
    from backend.probes.storage import no_drive_hint
    log = "ahci 0000:00:17.0: Found 1 remapped NVMe devices.\nahci 0000:00:17.0: Switch your BIOS from RAID to AHCI mode to use them"
    assert "AHCI/NVMe" in no_drive_hint(["SATA controller [0106]"], log)
