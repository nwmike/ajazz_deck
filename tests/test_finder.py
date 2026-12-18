"""Finder integration: parsing Finder's reply and $AJAZZ_FINDER_DIR in shell actions."""
import subprocess

import pytest

from ajazz_deck import actions, live


@pytest.mark.parametrize("app, yes", [
    ("Finder|com.apple.finder", True),
    ("Finder", True),
    ("Safari|com.apple.Safari", False),
    ("Finder Helper|com.example.finderhelper", False),
])
def test_is_finder(app, yes):
    assert live.is_finder(app) == yes


@pytest.mark.parametrize("reply, expected", [
    ("/Users/me/Desktop/|1|20", {"path": "/Users/me/Desktop/", "name": "Desktop", "items": 20, "selected": 1}),
    ("/|0|9", {"path": "/", "name": "/", "items": 9, "selected": 0}),
    ("|0|", {"path": "", "name": "Finder", "items": None, "selected": 0}),   # Recents / AirDrop
    ("/Volumes/My Disk/a|b/|0|3", {"path": "/Volumes/My Disk/a|b/", "name": "a|b", "items": 3, "selected": 0}),
    ("", None),                                                             # osascript failed
])
def test_finder_info_parsing(monkeypatch, reply, expected):
    monkeypatch.setattr(live, "IS_MAC", True)
    monkeypatch.setattr(live.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=reply + "\n", stderr=""))
    assert live.finder_info() == expected


def test_finder_info_off_mac(monkeypatch):
    monkeypatch.setattr(live, "IS_MAC", False)
    assert live.finder_info() is None


@pytest.mark.parametrize("finder, value", [
    ({"path": "/Users/me/Projects/", "name": "Projects", "items": 3, "selected": 0}, "/Users/me/Projects/"),
    (None, ""),
])
def test_shell_action_gets_finder_dir(monkeypatch, finder, value):
    seen = {}
    monkeypatch.setattr(actions.subprocess, "Popen", lambda cmd, shell, env: seen.update(cmd=cmd, env=env))
    with live.LIVE_LOCK:
        live.LIVE["finder"] = finder
    actions.run_action({"type": "shell", "command": 'echo "$AJAZZ_FINDER_DIR"'})
    assert seen["env"]["AJAZZ_FINDER_DIR"] == value
    assert seen["env"]["PATH"], "the rest of the environment is passed through"
