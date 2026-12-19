import pytest

from backend import profiles


def dmi(vendor, product, **kw):
    return {"sys_vendor": vendor, "product_name": product, **kw}


@pytest.mark.parametrize("product,expected", [
    ("CF-33LEPAZT3", "cf-33"), ("CF-31SBLAX1M", "cf-31"), ("CF-54D2900VM", "cf-54"), ("CF-20A0205VM", "cf-20"),
    ("FZ-G1F1001VM", "fz-g1"), ("FZ-G2ABHBXLM", "fz-g2"), ("FZ-M1CCLAXVM", "fz-m1"),
    ("FZ-55DZ0BVM", "fz-55"), ("FZ-40CC01KAM", "fz-40"),
])
def test_panasonic_models(product, expected):
    assert profiles.match(dmi("Panasonic Corporation", product))["id"] == expected


def test_dell_rugged():
    assert profiles.match(dmi("Dell Inc.", "Latitude 5430 Rugged"))["id"] == "dell-rugged-laptop"
    assert profiles.match(dmi("Dell Inc.", "Latitude 7230 Rugged Extreme Tablet"))["id"] == "dell-rugged-tablet"


def test_unknown_model_falls_back_to_generic():
    p = profiles.match(dmi("LENOVO", "20XW0026US"))
    assert p["id"] == "generic"
    assert "battery" in p["tiles"]


def test_profile_inherits_and_normalizes():
    p = profiles.match(dmi("Panasonic Corporation", "CF-31SBLAX1M"))
    assert p["expect"]["keyboard"] == "yes"        # YAML boolean turned back into the word
    assert p["expect"]["pen"] == "no"
    assert p["expect"]["wwan"] == "optional"       # inherited from generic.yaml
    assert "Screen scratches" in p["checklist"]    # generic checklist ...
    assert "Carry handle OK" in p["checklist"]     # ... plus model extras
    assert p["keyboard_layout"] == "laptop-us"


def test_tablet_hides_keyboard():
    p = profiles.match(dmi("Panasonic Corporation", "FZ-G1F1001VM"))
    assert p["expect"]["keyboard"] == "no" and "keyboard" not in p["tiles"]


def test_chromium_policy_allows_the_dashboard_address():
    """The kiosk's Chromium blocks every site except the allow-list. A wrong pattern
    (such as 'http://host:8080/*', where '/*' is taken literally) blocks the dashboard itself."""
    import json
    from pathlib import Path
    pol = json.loads((Path(__file__).resolve().parent.parent /
                      "live/config/includes.chroot/etc/chromium/policies/managed/benchcheck.json").read_text())
    assert "http://127.0.0.1:8080" in pol["URLAllowlist"]
    assert not any("/*" in u for u in pol["URLAllowlist"] if u.startswith("http"))
