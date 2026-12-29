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
    assert battery.collect() == {"packs": [], "ac_online": False, "charger": None}


def test_zero_cycles_on_a_worn_battery_means_not_reported():
    from backend.probes.battery import _cycles
    assert _cycles(0, 70.0) is None and _cycles(0, None) is None
    assert _cycles(0, 100.0) == 0 and _cycles(214, 92.0) == 214


def legion(sysroot, **over):
    """A Lenovo Legion held at 77% by conservation mode, on a 70 W USB-C charger."""
    files = {
        f"{PS}/BAT0/type": "Battery", f"{PS}/BAT0/status": "Not charging", f"{PS}/BAT0/energy_full_design": "80000000",
        f"{PS}/BAT0/energy_full": "74200000", f"{PS}/BAT0/energy_now": "57200000", f"{PS}/BAT0/capacity": "77",
        f"{PS}/BAT0/power_now": "0", f"{PS}/BAT0/voltage_now": "16180000", f"{PS}/ACAD/type": "Mains", f"{PS}/ACAD/online": "1",
        f"{PS}/ucsi-source-psy-USBC000:001/type": "USB", f"{PS}/ucsi-source-psy-USBC000:001/online": "1",
        "/sys/class/typec/port0-partner/usb_power_delivery/source-capabilities/1:fixed_supply/voltage": "5000mV",
        "/sys/class/typec/port0-partner/usb_power_delivery/source-capabilities/1:fixed_supply/maximum_current": "3000mA",
        "/sys/class/typec/port0-partner/usb_power_delivery/source-capabilities/4:fixed_supply/voltage": "20000mV",
        "/sys/class/typec/port0-partner/usb_power_delivery/source-capabilities/4:fixed_supply/maximum_current": "3500mA",
        f"{battery.CONSERVATION}/VPC2004:00/conservation_mode": "1", **over}
    return sysroot(files)


def test_held_by_the_battery_saver_is_explained(sysroot):
    legion(sysroot)
    r = battery.collect()
    assert r["charger"]["max_w"] == 70 and "20 V, 3.5 A" in r["charger"]["text"]
    assert r["packs"][0]["state"] == "idle" and "conservation mode" in r["packs"][0]["state_text"]


def test_what_the_battery_is_doing():
    def says(*a):
        return battery.explain(*a)
    assert says("Charging", 40, 45.2, True, None, False) == ("good", "Charging at 45.2 W")
    assert says("Discharging", 60, 12.0, True, None, False)[0] == "warn"
    assert "using 12.0 W" in says("Discharging", 60, 12.0, False, None, False)[1]
    assert "stop at 80%" in says("Not charging", 79, None, True, 80, False)[1]
    assert says("Not charging", 50, None, True, None, False)[0] == "warn"


class Job:
    def __init__(self, on_tick=lambda: None):
        self.on_tick, self.messages = on_tick, []

    def cancelled(self):
        self.on_tick()
        return False

    def update(self, **kw):
        self.messages.append(kw["message"])


def test_charging_test_lifts_the_limit_and_puts_it_back(sysroot, monkeypatch):
    root = legion(sysroot)
    saver = root / f"{battery.CONSERVATION}/VPC2004:00/conservation_mode".lstrip("/")
    clock = [0.0]
    monkeypatch.setattr(battery.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(battery.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))

    def laptop():                       # charging starts when the limit is gone
        if saver.read_text() == "0" and clock[0] >= 3:
            sysroot({f"{PS}/BAT0/status": "Charging", f"{PS}/BAT0/power_now": "41000000"})
    r = battery.charge_test(Job(laptop), seconds=10)
    assert (r["verdict"], r["avg_w"], r["peak_w"], r["max_w"], r["lifted"]) == ("good", 41.0, 41.0, 70, True)
    assert saver.read_text() == "1" and not battery._lifted


def test_charging_test_says_when_nothing_happens(sysroot, monkeypatch):
    legion(sysroot)
    clock = [0.0]
    monkeypatch.setattr(battery.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(battery.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    assert battery.charge_test(Job(), seconds=10)["verdict"] == "bad"
    sysroot({f"{PS}/ACAD/online": "0", f"{PS}/ucsi-source-psy-USBC000:001/online": "0"})
    assert "No charger" in battery.charge_test(Job())["error"]
