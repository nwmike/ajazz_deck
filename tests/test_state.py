"""Page navigation and automatic page switching (State)."""
import pytest
from ajazz_deck import config, live, state as state_mod


@pytest.fixture
def state():
    cfg = config.migrate({"v": 8, "pages": [
        {"name": "Home", "apps": [], "keys": {}},
        {"name": "Browsing", "apps": ["Safari", "Google Chrome"], "keys": {}},
        {"name": "Music", "apps": ["Spotify", "com.apple.Music"], "keys": {}},
        {"name": "Manual", "apps": [], "keys": {}},
    ]})
    return state_mod.State(cfg)


@pytest.mark.parametrize("app, page", [
    ("Safari|com.apple.Safari", 1),
    ("google chrome|com.google.Chrome", 1),      # case-insensitive
    ("Music|com.apple.Music", 2),                # bundle id in the page's list
    ("Muzak|com.apple.music", 2),                # bundle id alone is enough
    ("Spotify", 2),                              # no bundle id (Windows-style)
    ("Finder|com.apple.finder", None),
    ("Safar|com.apple.Safar", None),             # no partial matches
])
def test_page_for_app(state, app, page):
    assert state.page_for_app(app) == page


def test_front_app_switches_and_returns_home(state):
    state.on_front_app("Safari|com.apple.Safari")
    assert state.page == 1
    state.on_front_app("Spotify|com.spotify.client")
    assert state.page == 2
    state.on_front_app("Finder|com.apple.finder")
    assert state.page == 0, "leaving an auto page for an unknown app goes Home"


def test_front_app_leaves_manual_page_alone(state):
    state.go_page(3, manual=True)
    state.on_front_app("Finder|com.apple.finder")
    assert state.page == 3


def test_auto_switch_off(state):
    state.cfg["auto_switch"] = False
    state.on_front_app("Safari|com.apple.Safari")
    assert state.page == 0


def test_front_app_recorded_in_recent(state):
    for app in ("A|a", "B|b", "A|a"):
        state.on_front_app(app)
    assert live.live_get("front") == "A"
    assert live.live_get("recent") == ["A", "B"]


def test_go_page_next_prev_wrap_and_clamp(state):
    state.go_page("prev")
    assert state.page == 3
    state.go_page("next")
    assert state.page == 0
    state.go_page(99)
    assert state.page == 3
    state.go_page(-5)
    assert state.page == 0


def test_go_page_bumps_version_only_on_change(state):
    state.dirty = False
    v = state.version
    state.go_page(0)
    assert state.version == v and not state.dirty, "same page: no repaint"
    state.go_page(2)
    assert state.version == v + 1 and state.dirty
