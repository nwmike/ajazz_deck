"""migrate() must be additive: it may add pages and fields, never drop or rewrite user keys."""
import copy

import pytest

MY_KEY = {"label": "Mine", "color": "#123456", "action": {"type": "shell", "cmd": "echo hi"}}


@pytest.fixture
def no_spotify(deck, monkeypatch):
    monkeypatch.setattr(deck, "has_spotify", lambda: False)


@pytest.fixture
def with_spotify(deck, monkeypatch):
    monkeypatch.setattr(deck, "has_spotify", lambda: True)


def page_names(cfg):
    return [p["name"] for p in cfg["pages"]]


def test_v1_flat_keys_become_first_page(deck, with_spotify):
    old = {"brightness": 40, "keys": {"3": MY_KEY}}
    cfg = deck.migrate(old)
    assert cfg["v"] == 5
    assert cfg["pages"][0]["name"] == "Main"
    assert cfg["pages"][0]["keys"]["3"] == MY_KEY
    assert cfg["brightness"] == 40
    assert page_names(cfg)[1:] == ["Browsing", "Music", "Coding"]
    assert old == {"brightness": 40, "keys": {"3": MY_KEY}}, "input must not be mutated"


def test_v2_user_pages_kept_and_presets_added_once(deck, with_spotify):
    old = {"v": 2, "pages": [
        {"name": "Home", "keys": {"1": MY_KEY}},
        {"name": "music", "keys": {"9": MY_KEY}},       # user's own page, different case
    ]}
    cfg = deck.migrate(old)
    assert page_names(cfg) == ["Home", "music", "Browsing", "Coding"]
    assert cfg["pages"][0]["keys"] == {"1": MY_KEY}
    assert cfg["pages"][1]["keys"] == {"9": MY_KEY}, "user's Music page must not be replaced"


def test_migrate_is_idempotent(deck, with_spotify):
    once = deck.migrate({"v": 1, "pages": [{"name": "Home", "keys": {"2": MY_KEY}}]})
    assert deck.migrate(copy.deepcopy(once)) == once


def test_current_config_is_left_alone(deck, with_spotify):
    cfg = {"v": 5, "theme": "classic", "auto_switch": False, "brightness": 10,
           "side": {"type": "text", "height": 360, "text": "hi"},
           "pages": [{"name": "Only", "apps": [], "keys": {"1": MY_KEY}}]}
    assert deck.migrate(cfg) == cfg


def test_v3_preset_spotify_key_swapped_without_spotify(deck, no_spotify):
    preset_spotify = copy.deepcopy(deck.SPOTIFY_KEY)
    mine = {"glyph": "spotify", "label": "My Spotify", "action": {"type": "open", "target": "/x/Spotify.app"}}
    cfg = deck.migrate({"v": 3, "pages": [
        {"name": "Music", "apps": ["Music"], "keys": {"5": preset_spotify, "6": mine}}]})
    keys = cfg["pages"][0]["keys"]
    assert keys["5"] == deck.APPLE_MUSIC_KEY, "the preset key should switch to Apple Music"
    assert keys["6"] == mine, "a key the user made must not change"


def test_v3_spotify_key_kept_when_spotify_installed(deck, with_spotify):
    cfg = deck.migrate({"v": 3, "pages": [
        {"name": "Music", "apps": ["Music"], "keys": {"5": copy.deepcopy(deck.SPOTIFY_KEY)}}]})
    assert cfg["pages"][0]["keys"]["5"] == deck.SPOTIFY_KEY


def test_v4_music_page_gets_bundle_ids(deck, with_spotify):
    cfg = deck.migrate({"v": 4, "pages": [
        {"name": "Home", "apps": []},
        {"name": "Music", "apps": ["Spotify", "com.apple.Music"]}]})
    assert cfg["pages"][1]["apps"] == ["Spotify", "com.apple.Music", "com.spotify.client"]
    assert cfg["pages"][0]["apps"] == []


def test_default_config_is_current(deck):
    assert deck.migrate(copy.deepcopy(deck.DEFAULT_CONFIG)) == deck.DEFAULT_CONFIG
