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
    assert r["file"].startswith("CF-33LEPAZT3_1AKSA0001_") and r["persistent"]
    html = (tmp_path / "REPORTS" / r["file"]).read_text(encoding="utf-8")
    assert "86/86 keys" in html and "Scuffs / paint wear" in html
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html
    assert (tmp_path / "REPORTS" / r["file"].replace(".html", ".json")).exists()
