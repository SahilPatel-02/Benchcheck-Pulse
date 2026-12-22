"""QR part labels: the text format, the QR picture, and the parts list."""
import re

from backend import labels


def test_label_text_matches_the_agreed_format():
    assert labels.label_text("CF-54J0527VM", "8KTTA82662") == "P/N:CF-54J0527VM-S/N:8KTTA82662"
    # useless firmware placeholders are not turned into part numbers
    assert labels.label_text("To Be Filled By O.E.M.", "Default string") == "P/N:-S/N:"


def test_qr_svg_is_a_picture():
    svg = labels.qr_svg(labels.label_text("CF-54J0527VM", "8KTTA82662"))
    assert svg.lstrip().startswith("<svg") and "<path" in svg


def test_collect_parts_lists_what_the_unit_reports():
    system = {"dmi": {"sys_vendor": "Panasonic", "product_name": "CF-54", "product_serial": "8KTTA82662", "board_name": "B1"},
              "memory": {"modules": [{"slot": "DIMM A", "size": "8 GB", "part": "M471A1K43", "serial": "1234ABCD"}]}}
    battery = {"packs": [{"name": "BAT0", "model": "CF-VZSU1AW", "serial": "5KAAA1234"}]}
    storage = {"drives": [{"device": "nvme0n1", "model": "Samsung 980", "serial": "S5GXNX0T"}]}
    parts = labels.collect_parts(system, battery, storage)
    names = [p["part"] for p in parts]
    assert names[0].startswith("Unit: Panasonic CF-54") and parts[0]["sn"] == "8KTTA82662"
    assert any(n.startswith("RAM DIMM A") for n in names) and any(n.startswith("Battery") for n in names)
    assert any(n.startswith("Drive nvme0n1") for n in names)
    assert {"Detachable keyboard", "Screen", "Charger"} <= set(names)                     # filled in by hand
    assert all(p["auto"] is False for p in parts if p["part"] == "Charger")


def test_sheet_skips_parts_without_numbers_and_escapes_text():
    page = labels.sheet_html("Unit <x>", [{"part": "RAM <b>", "pn": "A-1", "sn": "S1"}, {"part": "Empty", "pn": "", "sn": ""}])
    assert "Unit &lt;x&gt;" in page and "RAM &lt;b&gt;" in page and "Empty" not in page
    assert len(re.findall(r'class="l"', page)) == 1
