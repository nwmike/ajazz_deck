"""Browser integration: reading the front tab, site icons, drawing, shell variables."""
import subprocess

import pytest

from ajazz_deck import actions, device, live, render


@pytest.mark.parametrize("app, name", [
    ("Safari|com.apple.Safari", "Safari"),
    ("Google Chrome|com.google.Chrome", "Google Chrome"),
    ("Arc|company.thebrowser.Browser", "Arc"),
    ("Firefox|org.mozilla.firefox", "Firefox"),
    ("Finder|com.apple.finder", None),
    ("Safari Technology Preview|com.apple.SafariTechnologyPreview", None),
])
def test_browser_of(app, name):
    assert live.browser_of(app) == name


def fake_osascript(monkeypatch, reply, seen=None):
    monkeypatch.setattr(live, "IS_MAC", True)

    def run(cmd, **k):
        if seen is not None:
            seen.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, stdout=reply + "\n", stderr="")
    monkeypatch.setattr(live.subprocess, "run", run)


@pytest.mark.parametrize("name", ["Safari", "Google Chrome", "Arc", "Brave Browser"])
def test_browser_info_reads_front_tab(monkeypatch, name):
    seen = []
    fake_osascript(monkeypatch, "normal\nhttps://www.github.com/a/b?x=1\nA | title\nwith a newline", seen)
    info = live.browser_info(name)
    assert info == {"browser": name, "url": "https://www.github.com/a/b?x=1",
                    "title": "A | title\nwith a newline", "site": "github.com", "private": False}
    assert f'tell application "{name}"' in seen[0]


def test_incognito_hides_tab(monkeypatch):
    fake_osascript(monkeypatch, "incognito\nhttps://secret.example/\nSecret")
    info = live.browser_info("Google Chrome")
    assert info["private"] and info["url"] == info["title"] == info["site"] == ""


@pytest.mark.parametrize("reply, expected_url", [("nowindow", ""), ("", None), ("garbage", None)])
def test_browser_info_no_window_or_failure(monkeypatch, reply, expected_url):
    fake_osascript(monkeypatch, reply)
    info = live.browser_info("Safari")
    assert (info["url"] if info else None) == expected_url


def test_firefox_never_runs_applescript(monkeypatch):
    seen = []
    fake_osascript(monkeypatch, "x", seen)
    assert live.browser_info("Firefox")["browser"] == "Firefox" and seen == []


def test_unknown_or_off_mac(monkeypatch):
    fake_osascript(monkeypatch, "normal\nhttps://a.b/\nT")
    assert live.browser_info("Opera") is None
    monkeypatch.setattr(live, "IS_MAC", False)
    assert live.browser_info("Safari") is None


@pytest.mark.parametrize("host, short", [
    ("github.com", "github.com"), ("app.example.tech", "example.tech"),
    ("news.bbc.co.uk", "bbc.co.uk"), ("a.b.c.example.com", "example.com"), ("localhost", "localhost"),
])
def test_short_site(host, short):
    assert render.short_site(host) == short


@pytest.mark.parametrize("site, glyph", [
    ("github.com", "github"), ("mail.google.com", "gmail"), ("docs.google.com", "file-document-outline"),
    ("google.com", "google"), ("x.com", "twitter"), ("dropbox.com", "web"), ("claude.ai", "robot-happy-outline"),
    ("example.org", "web"),
])
def test_site_glyph(site, glyph):
    br = {"browser": "Safari", "url": f"https://{site}/", "title": "t", "site": site, "private": False}
    assert render.browser_view(br)[0] == glyph


BR_CASES = [
    None,
    {"browser": "Safari", "url": "", "title": "", "site": "", "private": False},
    {"browser": "Firefox", "url": "", "title": "", "site": "", "private": False},
    {"browser": "Google Chrome", "url": "", "title": "", "site": "", "private": True},
    {"browser": "Safari", "url": "https://github.com/x", "title": "Pull requests", "site": "github.com",
     "private": False},
    {"browser": "Arc", "url": "https://en.wikipedia.org/wiki/X", "site": "en.wikipedia.org", "private": False,
     "title": "An extremely long article title that will need to wrap across several lines " * 3},
]


@pytest.mark.parametrize("theme", ["future", "classic"])
@pytest.mark.parametrize("i", range(len(BR_CASES)))
def test_browser_key_and_side_render(theme, i):
    with live.LIVE_LOCK:
        live.LIVE["browser"] = BR_CASES[i]
    key = render.render_key({"live": {"type": "browser"}, "color": "#38bdf8"}, theme, 12)
    assert key.size == (200, 200) and key.getpixel((5, 5)) != (60, 10, 10)
    side = render.render_side({"type": "auto", "height": 360}, theme, "Browsing")
    assert side.size == (device.SIDE_W, 360) and side.getpixel((5, 5)) != (60, 10, 10)


def test_shell_action_gets_browser_tab(monkeypatch):
    seen = {}
    monkeypatch.setattr(actions.subprocess, "Popen", lambda cmd, shell, env: seen.update(env=env))
    with live.LIVE_LOCK:
        live.LIVE["browser"] = BR_CASES[4]
    actions.run_action({"type": "shell", "command": "true"})
    assert seen["env"]["AJAZZ_BROWSER_URL"] == "https://github.com/x"
    assert seen["env"]["AJAZZ_BROWSER_TITLE"] == "Pull requests"
    with live.LIVE_LOCK:
        live.LIVE["browser"] = None
    actions.run_action({"type": "shell", "command": "true"})
    assert seen["env"]["AJAZZ_BROWSER_URL"] == ""
