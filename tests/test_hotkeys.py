from types import SimpleNamespace

from backend import hotkeys

K = SimpleNamespace(KEY_C=46, KEY_LEFTCTRL=29, KEY_RIGHTCTRL=97, KEY_LEFTALT=56, KEY_RIGHTALT=100)


def test_shortcut_needs_ctrl_and_alt():
    assert hotkeys.is_console_shortcut({46, 29, 56}, K) and hotkeys.is_console_shortcut({46, 97, 100}, K)
    assert not hotkeys.is_console_shortcut({46, 29}, K) and not hotkeys.is_console_shortcut({29, 56}, K)


def test_same_shortcut_goes_there_and_back(monkeypatch):
    calls = []
    monkeypatch.setattr(hotkeys.subprocess, "run", lambda cmd, **k: calls.append(cmd[1]) or SimpleNamespace(returncode=0))
    for active in ("tty1", "tty2"):
        monkeypatch.setattr(hotkeys, "read", lambda *a, active=active: active)
        assert hotkeys.toggle_console()
    assert calls == ["2", "1"]
