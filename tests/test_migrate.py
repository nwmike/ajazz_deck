"""migrate() must be additive: it may add pages and fields, never drop or rewrite user keys."""
import copy

import pytest
from ajazz_deck import config

MY_KEY = {"label": "Mine", "color": "#123456", "action": {"type": "shell", "cmd": "echo hi"}}


@pytest.fixture(params=[True, False], ids=["mac", "other"])
def mac(request, monkeypatch):
    """Run the test as macOS and as another OS (Finder preset is Mac-only)."""
    monkeypatch.setattr(config, "IS_MAC", request.param)
    monkeypatch.setattr(config, "IS_WIN", False)
    return request.param


def finder(mac):
    """Pages added on a Mac only."""
    return ["Finder", "Xcode"] if mac else []


@pytest.fixture
def no_spotify(monkeypatch):
    monkeypatch.setattr(config, "has_spotify", lambda: False)


@pytest.fixture
def with_spotify(monkeypatch):
    monkeypatch.setattr(config, "has_spotify", lambda: True)


def page_names(cfg):
    return [p["name"] for p in cfg["pages"]]


def test_v1_flat_keys_become_first_page(with_spotify, mac):
    old = {"brightness": 40, "keys": {"3": MY_KEY}}
    cfg = config.migrate(old)
    assert cfg["v"] == 10
    assert cfg["pages"][0]["name"] == "Main"
    assert cfg["pages"][0]["keys"]["3"] == MY_KEY
    assert cfg["brightness"] == 40
    assert page_names(cfg)[1:] == ["Browsing", "Music", "Coding"] + finder(mac)
    assert old == {"brightness": 40, "keys": {"3": MY_KEY}}, "input must not be mutated"


def test_v2_user_pages_kept_and_presets_added_once(with_spotify, mac):
    old = {"v": 2, "pages": [
        {"name": "Home", "keys": {"1": MY_KEY}},
        {"name": "music", "keys": {"9": MY_KEY}},       # user's own page, different case
    ]}
    cfg = config.migrate(old)
    assert page_names(cfg) == ["Home", "music", "Browsing", "Coding"] + finder(mac)
    assert cfg["pages"][0]["keys"] == {"1": MY_KEY}
    assert cfg["pages"][1]["keys"] == {"9": MY_KEY}, "user's Music page must not be replaced"


def test_migrate_is_idempotent(with_spotify, mac):
    once = config.migrate({"v": 1, "pages": [{"name": "Home", "keys": {"2": MY_KEY}}]})
    assert config.migrate(copy.deepcopy(once)) == once


def test_current_config_is_left_alone(with_spotify, mac):
    cfg = {"v": 10, "theme": "classic", "auto_switch": False, "brightness": 10,
           "side": {"type": "text", "height": 360, "text": "hi"},
           "pages": [{"name": "Only", "apps": [], "keys": {"1": MY_KEY}}]}
    assert config.migrate(cfg) == cfg


def test_v3_preset_spotify_key_swapped_without_spotify(no_spotify):
    preset_spotify = copy.deepcopy(config.SPOTIFY_KEY)
    mine = {"glyph": "spotify", "label": "My Spotify", "action": {"type": "open", "target": "/x/Spotify.app"}}
    cfg = config.migrate({"v": 3, "pages": [
        {"name": "Music", "apps": ["Music"], "keys": {"5": preset_spotify, "6": mine}}]})
    keys = cfg["pages"][0]["keys"]
    assert keys["5"] == config.APPLE_MUSIC_KEY, "the preset key should switch to Apple Music"
    assert keys["6"] == mine, "a key the user made must not change"


def test_v3_spotify_key_kept_when_spotify_installed(with_spotify):
    cfg = config.migrate({"v": 3, "pages": [
        {"name": "Music", "apps": ["Music"], "keys": {"5": copy.deepcopy(config.SPOTIFY_KEY)}}]})
    assert cfg["pages"][0]["keys"]["5"] == config.SPOTIFY_KEY


def test_v4_music_page_gets_bundle_ids(with_spotify):
    cfg = config.migrate({"v": 4, "pages": [
        {"name": "Home", "apps": []},
        {"name": "Music", "apps": ["Spotify", "com.apple.Music"]}]})
    assert cfg["pages"][1]["apps"] == ["Spotify", "com.apple.Music", "com.spotify.client"]
    assert cfg["pages"][0]["apps"] == []


def test_default_config_is_current():
    assert config.migrate(copy.deepcopy(config.DEFAULT_CONFIG)) == config.DEFAULT_CONFIG


def test_v5_gets_finder_page_on_mac_only(with_spotify, mac):
    cfg = config.migrate({"v": 5, "pages": [{"name": "Home", "keys": {"1": MY_KEY}}]})
    assert cfg["v"] == 10
    assert page_names(cfg) == ["Home"] + finder(mac)
    assert cfg["pages"][0]["keys"] == {"1": MY_KEY}
    if mac:
        assert cfg["pages"][1]["apps"] == ["Finder", "com.apple.finder"]
        assert cfg["pages"][1]["keys"]["1"]["live"] == {"type": "finder"}


def test_v5_existing_finder_page_not_replaced(with_spotify, mac):
    mine = {"name": "finder", "apps": ["Finder"], "keys": {"4": MY_KEY}}
    cfg = config.migrate({"v": 5, "pages": [{"name": "Home"}, mine]})
    assert page_names(cfg) == ["Home", "finder"] + (["Xcode"] if mac else [])
    assert cfg["pages"][1]["keys"] == {"4": MY_KEY}


def coding_v6():
    return {"name": "Coding", "apps": list(config.CODING_APPS_V6), "keys": {"1": MY_KEY}}


def test_v6_adds_xcode_page_and_moves_xcode_off_untouched_coding(with_spotify, mac):
    cfg = config.migrate({"v": 6, "pages": [{"name": "Home"}, coding_v6()]})
    assert cfg["v"] == 10
    assert page_names(cfg) == ["Home", "Coding"] + (["Xcode"] if mac else [])
    coding = cfg["pages"][1]
    assert coding["keys"] == {"1": MY_KEY}
    assert ("Xcode" in coding["apps"]) == (not mac), "only moved when the Xcode page was added"
    if mac:
        assert cfg["pages"][2]["apps"] == ["Xcode", "com.apple.dt.Xcode"]
        assert cfg["pages"][2]["keys"]["1"]["live"] == {"type": "xcode"}


def test_v6_edited_coding_list_left_alone(with_spotify, mac):
    edited = coding_v6()
    edited["apps"].append("Nova")
    cfg = config.migrate({"v": 6, "pages": [{"name": "Home"}, edited]})
    assert cfg["pages"][1]["apps"] == config.CODING_APPS_V6 + ["Nova"]


def test_v6_existing_xcode_page_kept_and_coding_untouched(with_spotify, mac):
    mine = {"name": "XCODE", "apps": ["Xcode"], "keys": {"2": MY_KEY}}
    cfg = config.migrate({"v": 6, "pages": [{"name": "Home"}, coding_v6(), mine]})
    assert page_names(cfg) == ["Home", "Coding", "XCODE"]
    assert cfg["pages"][1]["apps"] == config.CODING_APPS_V6
    assert cfg["pages"][2]["keys"] == {"2": MY_KEY}


def test_xcode_in_front_picks_xcode_page_after_upgrade(with_spotify, monkeypatch):
    from ajazz_deck import state as state_mod
    monkeypatch.setattr(config, "IS_MAC", True)
    cfg = config.migrate({"v": 6, "pages": [{"name": "Home"}, coding_v6()]})
    st = state_mod.State(cfg)
    assert page_names(cfg)[st.page_for_app("Xcode|com.apple.dt.Xcode")] == "Xcode"
    assert page_names(cfg)[st.page_for_app("Terminal|com.apple.Terminal")] == "Coding"


def browsing_v7(key12):
    return {"name": "Browsing", "apps": ["Safari"], "keys": {"1": MY_KEY, "12": key12}}


def test_v7_swaps_untouched_100_percent_key_on_mac(with_spotify, mac):
    cfg = config.migrate({"v": 7, "pages": [browsing_v7(copy.deepcopy(config.BROWSING_KEY12_V7))]})
    keys = cfg["pages"][0]["keys"]
    assert cfg["v"] == 10 and keys["1"] == MY_KEY
    assert keys["12"] == (config.TAB_KEY if mac else config.BROWSING_KEY12_V7)


def test_v7_edited_key_12_left_alone(with_spotify, mac):
    edited = dict(config.BROWSING_KEY12_V7, color="#ff0000")
    cfg = config.migrate({"v": 7, "pages": [browsing_v7(edited)]})
    assert cfg["pages"][0]["keys"]["12"] == edited


def test_new_config_browsing_key_12(with_spotify, mac):
    cfg = config.migrate({"v": 1, "pages": [{"name": "Home"}]})
    browsing = next(p for p in cfg["pages"] if p["name"] == "Browsing")
    assert browsing["keys"]["12"] == (config.TAB_KEY if mac else config.BROWSING_KEY12_V7)


@pytest.mark.parametrize("win", [True, False])
def test_v10_adds_flight_page_on_windows_only(monkeypatch, win):
    monkeypatch.setattr(config, "IS_WIN", win)
    home = {"name": "Home", "apps": [], "keys": {"1": MY_KEY}}
    cfg = config.migrate({"v": 9, "pages": [copy.deepcopy(home)]})
    assert page_names(cfg) == ["Home"] + (["Flight"] if win else []) and cfg["pages"][0] == home
    mine = {"name": "flight", "apps": [], "keys": {"3": MY_KEY}}
    assert config.migrate({"v": 9, "pages": [home, mine]})["pages"][1] == mine


def test_v9_adds_return_after_once(mac):
    pages = [{"name": "Home", "apps": [], "keys": {"1": MY_KEY}}]
    cfg = config.migrate({"v": 8, "pages": copy.deepcopy(pages)})
    assert cfg["v"] == 10 and cfg["return_after"] == 15 and cfg["pages"] == pages
    cfg["return_after"] = 0
    assert config.migrate(cfg)["return_after"] == 0
