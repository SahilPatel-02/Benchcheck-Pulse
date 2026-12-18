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
