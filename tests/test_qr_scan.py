"""Part scanning: reading SN / PN out of label text, decoding real QR images with the bundled
jsQR, and saving scanned parts in the report. The JavaScript is run with Node (skipped if missing)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def node(script, *args, stdin=None):
    r = subprocess.run([NODE, str(ROOT / "tests" / "js" / script), *args], input=stdin, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_parse_common_label_formats():
    cases = {
        "SN:ABC123456 PN:M471A1K43": ("ABC123456", "M471A1K43", "labels"),
        "S/N: 1A2B3C4D5E\nP/N: 0HX6Y9": ("1A2B3C4D5E", "0HX6Y9", "labels"),
        "Serial Number: CN0T12345\nPart Number: 0YT7F5": ("CN0T12345", "0YT7F5", "labels"),
        "PN CF-VZSU1AW SN 5KAAA1234": ("5KAAA1234", "CF-VZSU1AW", "labels"),
        '{"sn":"X-99887766","pn":"BAT-7788"}': ("X-99887766", "BAT-7788", "JSON"),
        '{"Serial Number":"ZZ1234567","Part Number":"PP7654321"}': ("ZZ1234567", "PP7654321", "JSON"),
        "https://support.example.com/p?sn=ABCD1234&pn=XYZ-5678": ("ABCD1234", "XYZ-5678", "web address"),
        "P/N:CF-54J0527VM-S/N:8KTTA82662": ("8KTTA82662", "CF-54J0527VM", "labels"),
        "P/N:-S/N:ABC12345": ("ABC12345", "", "labels"),
        "P/N:M471A1K43-S/N:": ("", "M471A1K43", "labels"),
        "S/N:XYZ98765-P/N:AB-12-CD": ("XYZ98765", "AB-12-CD", "labels"),
        "(01)00012345678905(21)SER998877(240)PART-42": ("SER998877", "PART-42", "GS1"),
    }
    got = node("parse.js", stdin=json.dumps(list(cases)))
    for text, g in zip(cases, got):
        assert (g["sn"], g["pn"], g["how"]) == cases[text], text


@needs_node
def test_parse_unlabelled_text_is_left_for_the_tech():
    got = node("parse.js", stdin=json.dumps(["JUSTONEWORD1234", "", "hello there"]))
    assert all(g["sn"] == "" and g["pn"] == "" for g in got)


@needs_node
def test_decode_real_qr_images(tmp_path):
    qrcode = pytest.importorskip("qrcode")
    for text in ["SN:ABC123456 PN:M471A1K43", '{"sn":"X-99887766","pn":"BAT-7788"}', "P/N:CF-54J0527VM-S/N:8KTTA82662"]:
        qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(text)
        qr.make(fit=True)
        m = qr.get_matrix()
        scale, n = 6, len(m)
        w = n * scale
        rgba = bytearray()
        for y in range(w):
            row = m[y // scale]
            for x in range(w):
                v = 0 if row[x // scale] else 255
                rgba += bytes((v, v, v, 255))
        f = tmp_path / "qr.rgba"
        f.write_bytes(bytes(rgba))
        assert node("decode_rgba.js", str(f), str(w), str(w))["data"] == text


def test_scanned_parts_are_saved_in_the_report(tmp_path, monkeypatch):
    from backend import report
    monkeypatch.setattr(report, "find_target", lambda: {"dir": str(tmp_path), "where": "test", "persistent": True})
    payload = {"results": {}, "grade": {"overall": "Amazon", "defects": []},
               "components": [{"part": "RAM DIMM1", "sn": "ABC123456", "pn": "M471A1K43"},
                              {"part": "Battery <b>x</b>", "sn": "", "pn": "BAT-1"}]}
    r = report.save(payload, {"dmi": {"product_name": "T", "product_serial": "1"}, "cpu": {}, "memory": {"modules": []}, "gpu": [], "displays": []},
                    {"packs": []}, {"drives": []}, {"name": "x", "id": "x"})
    html = (tmp_path / r["file"]).read_text(encoding="utf-8")
    assert "ABC123456" in html and "M471A1K43" in html and "BAT-1" in html
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html          # label text is escaped
    assert json.loads(next(tmp_path.rglob("*.json")).read_text())["components"][0]["sn"] == "ABC123456"
