from backend import report


def test_report_written_with_escaped_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "find_target", lambda: {"dir": str(tmp_path / "REPORTS"), "where": "test", "persistent": True})
    system = {"dmi": {"sys_vendor": "Panasonic Corporation", "product_name": "CF-33LEPAZT3", "product_serial": "1AKSA0001",
                      "chassis_name": "Detachable"},
              "cpu": {"model": "Intel Core i5-7300U", "threads": 4}, "memory": {"total_gb": 15.5, "modules": []},
              "gpu": ["Intel HD 620"], "displays": [{"connector": "eDP-1", "resolution": "2160x1440"}]}
    payload = {"results": {"keyboard": {"status": "pass", "summary": "86/86 keys", "label": "Keyboard"}},
               "grade": {"overall": "B", "screen": "A", "defects": ["Scuffs / paint wear"], "notes": "<script>x</script>"}}
    r = report.save(payload, system, {"packs": [], "ac_online": True}, {"drives": []}, {"id": "cf-33", "name": "CF-33"})
    assert r["file"].startswith("CF-33LEPAZT3_1AKSA0001/CF-33LEPAZT3_1AKSA0001_") and r["persistent"]
    html = (tmp_path / "REPORTS" / r["file"]).read_text(encoding="utf-8")
    assert "86/86 keys" in html and "Scuffs / paint wear" in html
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html
    assert (tmp_path / "REPORTS" / r["file"].replace(".html", ".json")).exists()


def test_find_a_unit_lists_every_report(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "find_target", lambda: {"dir": str(tmp_path / "REPORTS"), "where": "test", "persistent": True})

    def save(serial, tag, name="CF-54-3"):
        return report.save({"results": {"ports": {"status": "fail", "label": "Ports"}}, "grade": {"tag": tag, "overall": "Amazon", "defects": []}},
                           {"dmi": {"product_name": name, "product_serial": serial}, "cpu": {}, "memory": {}, "gpu": [], "displays": []},
                           {"packs": []}, {"drives": []}, {"id": "x", "name": "x"}, {"verdict": "locked", "findings": []})
    a = save("8KTTA1", "=2+2")
    save("8KTTA2", "<b>7</b>")
    folder = tmp_path / "REPORTS"
    old = (folder / a["file"]).read_text(encoding="utf-8")                      # as saved by earlier versions, without a unit folder
    (folder / "OLD_1.html").write_text(old, encoding="utf-8")
    (folder / "OLD_1.json").write_text((folder / a["file"].replace(".html", ".json")).read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "broken.html").write_text("")
    (folder / "broken.json").write_text("{")
    save("8KTTA3", "")
    page = (folder / "FIND-A-UNIT.html").read_text(encoding="utf-8")
    assert all(s in page for s in ("8KTTA1", "8KTTA2", "8KTTA3", "OLD_1.html", "Lock found")) and "<b>7</b>" not in page
    sheet = (folder / "units.csv").read_text(encoding="utf-8-sig")
    assert len(sheet.strip().splitlines()) == 5 and "'=2+2" in sheet
