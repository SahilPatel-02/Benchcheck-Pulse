from backend.probes import battery

PS = "/sys/class/power_supply"


def test_two_packs_energy_and_charge(sysroot):
    sysroot({
        # CF-33 style: two packs reporting energy (µWh)
        f"{PS}/BAT0/type": "Battery", f"{PS}/BAT0/present": "1", f"{PS}/BAT0/status": "Charging",
        f"{PS}/BAT0/energy_full_design": "43000000", f"{PS}/BAT0/energy_full": "38700000",
        f"{PS}/BAT0/energy_now": "20000000", f"{PS}/BAT0/capacity": "51", f"{PS}/BAT0/cycle_count": "212",
        f"{PS}/BAT0/manufacturer": "Panasonic", f"{PS}/BAT0/model_name": "CF-VZSU1",
        # worn pack reporting charge (µAh)
        f"{PS}/BAT1/type": "Battery", f"{PS}/BAT1/status": "Discharging",
        f"{PS}/BAT1/charge_full_design": "6000000", f"{PS}/BAT1/charge_full": "3300000",
        f"{PS}/BAT1/charge_now": "1000000",
        # AC adapter
        f"{PS}/AC/type": "Mains", f"{PS}/AC/online": "1",
        # a pen battery must be ignored
        f"{PS}/hid-pen-battery/type": "Battery", f"{PS}/hid-pen-battery/scope": "Device",
    })
    r = battery.collect()
    assert r["ac_online"] is True
    assert [p["name"] for p in r["packs"]] == ["BAT0", "BAT1"]
    b0, b1 = r["packs"]
    assert b0["health_pct"] == 90.0 and b0["verdict"] == "good" and b0["unit"] == "Wh"
    assert b0["design"] == 43.0 and b0["full"] == 38.7 and b0["cycles"] == 212
    assert b1["health_pct"] == 55.0 and b1["verdict"] == "bad" and b1["unit"] == "mAh"
    assert b1["design"] == 6000 and b1["cycles"] is None


def test_warn_band_and_missing_data(sysroot):
    sysroot({
        f"{PS}/BAT0/type": "Battery", f"{PS}/BAT0/energy_full_design": "50000000", f"{PS}/BAT0/energy_full": "35000000",
        f"{PS}/BAT1/type": "Battery",  # no capacity data at all
    })
    b0, b1 = battery.collect()["packs"]
    assert b0["verdict"] == "warn" and b0["health_pct"] == 70.0
    assert b1["verdict"] == "unknown" and b1["health_pct"] is None


def test_no_battery(sysroot):
    sysroot({f"{PS}/AC/type": "Mains", f"{PS}/AC/online": "0"})
    assert battery.collect() == {"packs": [], "ac_online": False}


def test_zero_cycles_on_a_worn_battery_means_not_reported():
    from backend.probes.battery import _cycles
    assert _cycles(0, 70.0) is None and _cycles(0, None) is None
    assert _cycles(0, 100.0) == 0 and _cycles(214, 92.0) == 214
