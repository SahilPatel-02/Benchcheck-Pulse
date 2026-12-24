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
    assert p["keyboard_layout"] == "full-us"


def test_tablet_hides_keyboard():
    p = profiles.match(dmi("Panasonic Corporation", "FZ-G1F1001VM"))
    assert p["expect"]["keyboard"] == "no" and "keyboard" not in p["tiles"]


def test_chromium_policy_allows_the_dashboard_address():
    """The kiosk's Chromium blocks every site except the allow-list. A wrong pattern
    (such as 'http://host:8080/*', where '/*' is taken literally) blocks the dashboard itself."""
    import json
    from pathlib import Path
    pol = json.loads((Path(__file__).resolve().parent.parent /
                      "live/config/includes.chroot/etc/chromium/policies/managed/pulse.json").read_text())
    assert "http://127.0.0.1:8080" in pol["URLAllowlist"]
    assert not any("/*" in u for u in pol["URLAllowlist"] if u.startswith("http"))


def test_keyboard_layouts_are_valid():
    """Every layout file must parse, use evdev KEY_ names, not list a key twice, and (for the
    positioned format) not draw two keys on top of each other."""
    import json
    from pathlib import Path
    folder = Path(__file__).resolve().parent.parent / "ui" / "layouts"
    for f in folder.glob("*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        codes = []
        if "keys" in data:
            for k in data["keys"]:
                codes.append(k[0])
        else:
            for row in data["rows"]:
                for k in row:
                    if k is None or isinstance(k, dict):
                        continue  # spacer
                    codes.append("KEY_" + k.upper() if isinstance(k, str) else k[0])
        assert all(c.startswith("KEY_") for c in codes), f.name
        assert len(codes) == len(set(codes)), (f.name, [c for c in codes if codes.count(c) > 1])
    full = json.loads((folder / "full-us.json").read_text(encoding="utf-8"))
    keys = full["keys"]
    flat = [k[0] for k in keys]
    for needed in ("KEY_KP0", "KEY_KPENTER", "KEY_NUMLOCK", "KEY_PAUSE", "KEY_RIGHTMETA", "KEY_LEFTMETA", "KEY_F12", "KEY_COMPOSE"):
        assert needed in flat
    assert len(keys) == 104                             # the whole full-size board, always tested
    for i, a in enumerate(keys):                       # no two keys overlap, and all fit in the drawing
        assert a[2] + a[4] <= full["width"] + 1e-6 and a[3] + a[5] <= full["height"] + 1e-6, a[0]
        for b in keys[i + 1:]:
            apart = a[2] + a[4] <= b[2] + 1e-6 or b[2] + b[4] <= a[2] + 1e-6 or a[3] + a[5] <= b[3] + 1e-6 or b[3] + b[5] <= a[3] + 1e-6
            assert apart, (a[0], b[0])
