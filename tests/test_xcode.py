"""Xcode integration: reading Xcode's reply, its DerivedData build logs, how each state is
shown, and the "xcode" action. Uses a fake DerivedData folder; no Xcode needed."""
import os
import plistlib
import subprocess
import time

import pytest

from ajazz_deck import actions, device, live, render

PROJECT = "/Users/me/Code/My App/MyApp.xcodeproj"


def log_entry(title, status, started, stopped, errors=0, warnings=0, tests=0):
    return {"title": title, "timeStartedRecording": started - live.MAC_EPOCH,
            "timeStoppedRecording": stopped - live.MAC_EPOCH,
            "primaryObservable": {"highLevelStatus": status, "totalNumberOfErrors": errors,
                                  "totalNumberOfWarnings": warnings, "totalNumberOfTestFailures": tests}}


@pytest.fixture
def derived(tmp_path, monkeypatch):
    """A DerivedData folder with one project and helpers to write its logs."""
    dd = tmp_path / "DerivedData"
    proj = dd / "MyApp-abcdef"
    for kind in ("Build", "Test"):
        (proj / "Logs" / kind).mkdir(parents=True)
    with open(proj / "info.plist", "wb") as f:
        plistlib.dump({"WorkspacePath": PROJECT}, f)
    # another project that must not be confused with this one
    other = dd / "MyApp-zzzzzz"
    other.mkdir()
    with open(other / "info.plist", "wb") as f:
        plistlib.dump({"WorkspacePath": "/elsewhere/MyApp.xcodeproj"}, f)
    monkeypatch.setattr(live, "DERIVED_DATA", str(dd))
    monkeypatch.setattr(live, "_dd", {"map": {}, "scanned": 0})
    monkeypatch.setattr(live, "_manifests", {})

    writes = []

    def write(kind, *entries):
        writes.append(kind)
        path = proj / "Logs" / kind / "LogStoreManifest.plist"
        with open(path, "wb") as f:
            plistlib.dump({"logFormatVersion": 11, "logs": {str(i): e for i, e in enumerate(entries)}}, f)
        os.utime(path, (time.time(), time.time() + len(writes)))  # new mtime each write, even on a coarse clock
    return write


def fake_osascript(monkeypatch, reply):
    monkeypatch.setattr(live, "IS_MAC", True)
    monkeypatch.setattr(live.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=reply + "\n", stderr=""))


@pytest.mark.parametrize("app, yes", [
    ("Xcode|com.apple.dt.Xcode", True),
    ("Xcode", True),
    ("Xcode Helper|com.example.helper", False),
    ("Simulator|com.apple.iphonesimulator", False),
])
def test_is_xcode(app, yes):
    assert live.is_xcode(app) == yes


def test_newest_build_or_test_result_wins(derived):
    now = time.time()
    derived("Build", log_entry("Build MyApp", "S", now - 300, now - 290),
            log_entry("Build MyApp", "E", now - 100, now - 95, errors=2))
    derived("Test", log_entry("Test MyApp", "W", now - 200, now - 150, warnings=1))
    last = live.xcode_last_result(PROJECT)
    assert last["title"] == "Build MyApp" and last["status"] == "E" and last["errors"] == 2
    assert last["finished"] == pytest.approx(now - 95)
    derived("Test", log_entry("Test MyApp", "S", now - 60, now - 10, tests=3))
    assert live.xcode_last_result(PROJECT)["test_failures"] == 3


def test_unknown_project_has_no_result(derived):
    assert live.xcode_last_result("/not/a/project.xcodeproj") is None


@pytest.mark.parametrize("reply, running, scheme", [
    (f"{PROJECT}|MyApp|running~false", True, "MyApp"),
    (f"{PROJECT}|MyApp|not yet started~false", True, "MyApp"),
    (f"{PROJECT}|MyApp|succeeded~true", False, "MyApp"),
    (f"{PROJECT}|MyApp|", False, "MyApp"),                 # nothing started from the deck yet
    (f"{PROJECT}||", False, ""),                           # no scheme
])
def test_xcode_info_parsing(derived, monkeypatch, reply, running, scheme):
    fake_osascript(monkeypatch, reply)
    xc = live.xcode_info()
    assert xc["project"] == "MyApp" and xc["path"] == PROJECT
    assert xc["running"] == running and xc["scheme"] == scheme


def test_xcode_info_no_project_and_failure(monkeypatch):
    fake_osascript(monkeypatch, "none")
    assert live.xcode_info()["project"] is None
    fake_osascript(monkeypatch, "")
    assert live.xcode_info() is None
    monkeypatch.setattr(live, "IS_MAC", False)
    assert live.xcode_info() is None


def test_running_action_name_comes_from_the_deck(derived, monkeypatch):
    fake_osascript(monkeypatch, f"{PROJECT}|MyApp|running~false")
    with live.LIVE_LOCK:
        live.LIVE["xcode_pending"] = {"do": "test", "t": time.time()}
    assert live.xcode_info()["action"] == "test"
    assert render.xcode_view(live.xcode_info())["headline"] == "Testing"


def xc(last=None, running=False, action=None, project="MyApp"):
    return {"project": project, "path": PROJECT, "scheme": "MyApp", "running": running,
            "action": action, "last": last}


def last(status="S", errors=0, warnings=0, tests=0, title="Build MyApp", age=30):
    now = time.time()
    return {"title": title, "status": status, "errors": errors, "warnings": warnings,
            "test_failures": tests, "started": now - age - 20, "finished": now - age}


@pytest.mark.parametrize("data, state, headline", [
    (None, "idle", "Xcode"),
    (xc(project=None), "idle", "No project"),
    (xc(), "idle", "No builds"),
    (xc(running=True, action="build"), "running", "Building"),
    (xc(running=True), "running", "Working"),
    (xc(last("S")), "ok", "Build OK"),
    (xc(last("S", title="Analyze MyApp")), "ok", "Analyze OK"),
    (xc(last("W", warnings=1)), "warnings", "1 warning"),
    (xc(last("W", warnings=3)), "warnings", "3 warnings"),
    (xc(last("E", errors=2, warnings=5)), "failed", "2 errors"),
    (xc(last("E")), "failed", "Build failed"),
    (xc(last("S", tests=4, title="Test MyApp")), "failed", "4 failed"),
    (xc(last("C")), "stopped", "Build stopped"),
    (xc(last("E", errors=1), running=True, action="build"), "running", "Building"),  # running beats old result
])
def test_xcode_view(data, state, headline):
    v = render.xcode_view(data)
    assert (v["state"], v["headline"]) == (state, headline)


@pytest.mark.parametrize("seconds, text", [(5, "now"), (125, "2 min"), (7300, "2 h"), (200000, "2 d")])
def test_ago(seconds, text):
    assert render.ago(time.time() - seconds) == text


XC_CASES = [None, xc(project=None), xc(), xc(running=True, action="run"), xc(last("S")),
            xc(last("W", warnings=12)), xc(last("E", errors=3, warnings=2)),
            xc(last("S", tests=1, title="Test A Very Long Scheme Name"), project="A Really Long Project Name")]


@pytest.mark.parametrize("theme", ["future", "classic"])
@pytest.mark.parametrize("i", range(len(XC_CASES)))
def test_xcode_key_and_side_render(theme, i):
    with live.LIVE_LOCK:
        live.LIVE["xcode"] = XC_CASES[i]
    key = render.render_key({"live": {"type": "xcode"}, "color": "#38bdf8"}, theme, 1)
    assert key.size == (200, 200) and key.getpixel((5, 5)) != (60, 10, 10)
    side = render.render_side({"type": "auto", "height": 360}, theme, "Xcode")
    assert side.size == (device.SIDE_W, 360) and side.getpixel((5, 5)) != (60, 10, 10)


@pytest.mark.parametrize("do, sent", [("build", True), ("test", True), ("stop", True),
                                      ("rm -rf", False), ("open", False)])
def test_xcode_action(monkeypatch, do, sent):
    calls = []
    monkeypatch.setattr(actions, "IS_MAC", True)
    monkeypatch.setattr(actions, "_running", lambda app: app == "Xcode")
    monkeypatch.setattr(actions.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    with live.LIVE_LOCK:
        live.LIVE["xcode_pending"] = None
    actions.run_action({"type": "xcode", "do": do})
    if sent:
        assert calls == [["osascript", "-e", f'tell application "Xcode" to {do} active workspace document']]
        assert live.live_get("xcode_pending")["do"] == do
    else:
        assert calls == [] and live.live_get("xcode_pending") is None


def test_xcode_action_skipped_when_xcode_not_running(monkeypatch):
    calls = []
    monkeypatch.setattr(actions, "IS_MAC", True)
    monkeypatch.setattr(actions, "_running", lambda app: False)
    monkeypatch.setattr(actions.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    actions.run_action({"type": "xcode", "do": "build"})
    assert calls == [], "never ask macOS to launch Xcode just to build"
