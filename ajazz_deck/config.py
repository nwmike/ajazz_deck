"""Preset pages, the default config, migrate() (must stay additive) and load/save."""
import copy
import json
import os

from .common import CONFIG_PATH, DATA_DIR, ICON_DIR, IS_MAC, IS_WIN

def _k(glyph, label, color, action):
    return {"glyph": glyph, "label": label, "color": color, "action": action}


def _keys(combo):
    return {"type": "keys", "combo": combo}


HOME_KEY = _k("home", "Home", "#64748b", {"type": "page", "page": 0})
SPOTIFY_KEY = _k("spotify", "Spotify", "#22c55e", {"type": "open", "target": "/Applications/Spotify.app"})
APPLE_MUSIC_KEY = _k("music-circle", "Music", "#fb7185", {"type": "open", "target": "/System/Applications/Music.app"})


def has_spotify():
    if IS_MAC:
        return any(os.path.exists(p) for p in ("/Applications/Spotify.app",
                                                os.path.expanduser("~/Applications/Spotify.app")))
    return True  # can't cheaply tell on Windows; keep Spotify there


def player_key():
    """The 'open my music app' key: Spotify if installed, otherwise Apple Music."""
    return copy.deepcopy(SPOTIFY_KEY if has_spotify() else APPLE_MUSIC_KEY)

PRESET_PAGES = [
    {"name": "Browsing",
     "apps": ["Safari", "Google Chrome", "chrome", "Arc", "Firefox", "Microsoft Edge", "msedge",
              "Brave Browser", "brave", "Opera"],
     "keys": {
         "1": _k("arrow-left", "Back", "#38bdf8", _keys("cmd+[")),
         "2": _k("arrow-right", "Forward", "#38bdf8", _keys("cmd+]")),
         "3": _k("refresh", "Reload", "#38bdf8", _keys("cmd+r")),
         "4": _k("tab-plus", "New tab", "#22d3ee", _keys("cmd+t")),
         "5": _k("tab-remove", "Close tab", "#f87171", _keys("cmd+w")),
         "6": _k("tab-unselected", "Reopen", "#22d3ee", _keys("cmd+shift+t")),
         "7": _k("form-textbox", "Address", "#a78bfa", _keys("cmd+l")),
         "8": _k("chevron-left", "Prev tab", "#38bdf8", _keys("ctrl+shift+tab")),
         "9": _k("chevron-right", "Next tab", "#38bdf8", _keys("ctrl+tab")),
         "10": _k("magnify", "Find", "#a78bfa", _keys("cmd+f")),
         "11": _k("magnify-minus-outline", "Zoom out", "#94a3b8", _keys("cmd+-")),
         "12": _k("magnify-close", "100%", "#94a3b8", _keys("cmd+0")),
         "13": _k("magnify-plus-outline", "Zoom in", "#94a3b8", _keys("cmd+=")),
         "14": _k("incognito", "Private", "#f472b6", _keys("cmd+shift+n")),
         "15": HOME_KEY}},
    {"name": "Music",
     "apps": ["Spotify", "Music", "spotify", "com.apple.Music", "com.spotify.client"],
     "keys": {
         "1": {"live": {"type": "nowplaying"}, "color": "#34d399", "action": _keys("play")},
         "2": _k("skip-previous", "Prev", "#34d399", _keys("prev")),
         "3": _k("play-pause", "Play", "#34d399", _keys("play")),
         "4": _k("skip-next", "Next", "#34d399", _keys("next")),
         "5": "PLAYER",
         "6": _k("volume-minus", "Vol -", "#fbbf24", _keys("voldown")),
         "7": _k("volume-off", "Mute", "#f87171", _keys("mute")),
         "8": _k("volume-plus", "Vol +", "#fbbf24", _keys("volup")),
         "15": HOME_KEY}},
    {"name": "Coding",
     "apps": ["Code", "Visual Studio Code", "Cursor", "Terminal", "iTerm2", "Ghostty",
              "WindowsTerminal", "PyCharm", "IntelliJ IDEA"],
     "keys": {
         "1": _k("file-search-outline", "Open file", "#a78bfa", _keys("cmd+p")),
         "2": _k("console-line", "Commands", "#a78bfa", _keys("cmd+shift+p")),
         "3": _k("hammer-wrench", "Build", "#fbbf24", _keys("cmd+shift+b")),
         "4": _k("play", "Run", "#34d399", _keys("f5")),
         "5": _k("stop", "Stop", "#f87171", _keys("shift+f5")),
         "6": _k("text-search", "Search", "#38bdf8", _keys("cmd+shift+f")),
         "7": _k("source-branch", "Git", "#fb923c", _keys("ctrl+shift+g")),
         "8": _k("console", "Terminal", "#38bdf8", _keys("ctrl+`")),
         "9": _k("comment-outline", "Comment", "#94a3b8", _keys("cmd+/")),
         "10": _k("format-align-left", "Format", "#94a3b8", _keys("shift+alt+f")),
         "11": {"live": {"type": "cpu"}, "color": "#22d3ee"},
         "12": {"live": {"type": "mem"}, "color": "#a78bfa"},
         "13": {"live": {"type": "clock"}, "color": "#38bdf8"},
         "14": _k("content-save-all", "Save all", "#34d399", _keys("cmd+alt+s")),
         "15": HOME_KEY}},
]

def _shell(command):
    return {"type": "shell", "command": command}


def _xcode(do):
    return {"type": "xcode", "do": do}


# Pages that only make sense on a Mac (added there only).
MAC_PRESET_PAGES = [
    {"name": "Finder",
     "apps": ["Finder", "com.apple.finder"],
     "keys": {
         "1": {"live": {"type": "finder"}, "color": "#60a5fa", "action": _keys("cmd+shift+g")},
         "2": _k("arrow-left", "Back", "#60a5fa", _keys("cmd+[")),
         "3": _k("arrow-right", "Forward", "#60a5fa", _keys("cmd+]")),
         "4": _k("folder-arrow-up-outline", "Up", "#60a5fa", _keys("cmd+up")),
         "5": _k("folder-search-outline", "Go to", "#a78bfa", _keys("cmd+shift+g")),
         "6": _k("console", "Terminal", "#34d399", _shell('open -a Terminal "${AJAZZ_FINDER_DIR:-$HOME}"')),
         "7": _k("content-copy", "Copy path", "#a78bfa", _keys("cmd+alt+c")),
         "8": _k("folder-plus-outline", "New folder", "#fbbf24", _keys("cmd+shift+n")),
         "9": _k("eye-off-outline", "Hidden", "#94a3b8", _keys("cmd+shift+.")),
         "10": _k("information-outline", "Info", "#94a3b8", _keys("cmd+i")),
         "11": _k("download", "Downloads", "#38bdf8", _keys("cmd+alt+l")),
         "12": _k("home-account", "Home", "#38bdf8", _keys("cmd+shift+h")),
         "13": _k("apps", "Apps", "#38bdf8", _keys("cmd+shift+a")),
         "14": _k("file-eye-outline", "Preview", "#f472b6", _keys("space")),
         "15": HOME_KEY}},
    {"name": "Xcode",
     "apps": ["Xcode", "com.apple.dt.Xcode"],
     "keys": {
         "1": {"live": {"type": "xcode"}, "color": "#38bdf8", "action": _xcode("build")},
         "2": _k("play", "Run", "#34d399", _xcode("run")),
         "3": _k("stop", "Stop", "#f87171", _keys("cmd+.")),
         "4": _k("flask-outline", "Test", "#a78bfa", _xcode("test")),
         "5": _k("broom", "Clean", "#fbbf24", _keys("cmd+shift+k")),
         "6": _k("file-search-outline", "Open quickly", "#a78bfa", _keys("cmd+shift+o")),
         "7": _k("text-search", "Find", "#38bdf8", _keys("cmd+shift+f")),
         "8": _k("chevron-up", "Prev issue", "#fbbf24", _keys("cmd+shift+'")),
         "9": _k("chevron-down", "Next issue", "#fbbf24", _keys("cmd+'")),
         "10": _k("comment-outline", "Comment", "#94a3b8", _keys("cmd+/")),
         "11": _k("dock-left", "Navigator", "#64748b", _keys("cmd+0")),
         "12": _k("dock-bottom", "Debug area", "#64748b", _keys("cmd+shift+y")),
         "13": _k("dock-right", "Inspector", "#64748b", _keys("cmd+alt+0")),
         "14": _k("eye-outline", "Canvas", "#f472b6", _keys("cmd+alt+enter")),
         "15": HOME_KEY}},
]


def _sim(show, color, do=None):
    k = {"live": {"type": "sim", "show": show}, "color": color}
    return dict(k, action={"type": "sim", "do": do}) if do else k


# Microsoft Flight Simulator (Windows only), laid out for small propeller planes.
FLIGHT_PAGE = {
    "name": "Flight",
    "apps": ["FlightSimulator2024", "FlightSimulator"],
    "keys": {
        "1": _k("chevron-up", "Flaps up", "#38bdf8", {"type": "sim", "do": "flaps_up"}),
        "2": _sim("flaps", "#38bdf8"),
        "3": _k("chevron-down", "Flaps down", "#38bdf8", {"type": "sim", "do": "flaps_down"}),
        "4": _k("arrow-bottom-right", "Nose down", "#a78bfa", {"type": "sim", "do": "trim_down"}),
        "5": _k("arrow-top-right", "Nose up", "#a78bfa", {"type": "sim", "do": "trim_up"}),
        "6": _sim("landing_light", "#fbbf24", "landing_light"),
        "7": _sim("taxi_light", "#fbbf24", "taxi_light"),
        "8": _sim("nav_light", "#34d399", "nav_light"),
        "9": _sim("strobe_light", "#22d3ee", "strobe_light"),
        "10": _sim("beacon_light", "#fb923c", "beacon_light"),
        "11": _sim("parking_brake", "#f87171", "parking_brake"),
        "12": _sim("fuel_pump", "#fb923c", "fuel_pump"),
        "13": _sim("pitot_heat", "#fb923c", "pitot_heat"),
        "14": _sim("fuel", "#34d399"),
        "15": HOME_KEY}}
# Browsing page key 12 before v8, and the live tab key that replaces it on macOS.
BROWSING_KEY12_V7 = _k("magnify-close", "100%", "#94a3b8", _keys("cmd+0"))
TAB_KEY = {"live": {"type": "browser"}, "color": "#38bdf8",
           "action": {"type": "shell", "command": 'printf %s "$AJAZZ_BROWSER_URL" | pbcopy'}}
# The Coding page's app list as v6 and earlier created it (it included Xcode).
CODING_APPS_V6 = ["Code", "Visual Studio Code", "Cursor", "Xcode", "Terminal", "iTerm2", "Ghostty",
                  "WindowsTerminal", "PyCharm", "IntelliJ IDEA"]


def mac_preset(name):
    return copy.deepcopy(next(p for p in MAC_PRESET_PAGES if p["name"] == name))


def preset_pages():
    pages = copy.deepcopy(PRESET_PAGES + (MAC_PRESET_PAGES if IS_MAC else []) + ([FLIGHT_PAGE] if IS_WIN else []))
    if IS_MAC:  # the tab title can only be read on macOS
        next(p for p in pages if p["name"] == "Browsing")["keys"]["12"] = copy.deepcopy(TAB_KEY)
    for p in pages:
        for pos, k in list(p["keys"].items()):
            if k == "PLAYER":
                p["keys"][pos] = player_key()
    return pages


DEFAULT_CONFIG = {
    "v": 10,
    "theme": "future",
    "auto_switch": True,
    "return_after": 15,
    "brightness": 70,
    "side": {"type": "auto", "height": 360, "color": "#05080f", "text": "", "image": ""},
    "pages": [{"name": "Home", "apps": [], "keys": {
        "1": {"glyph": "pencil", "label": "Editor", "color": "#818cf8", "action": {"type": "editor"}},
    }}] + preset_pages(),
}


def migrate(old: dict) -> dict:
    """Bring any older config up to date (adds presets once, never removes anything)."""
    cfg = copy.deepcopy(old)
    if "pages" not in cfg:
        cfg["pages"] = [{"name": "Main", "keys": cfg.pop("keys", {})}]
    for p in cfg["pages"]:
        p.setdefault("keys", {})
        p.setdefault("apps", [])
    cfg.setdefault("brightness", 70)
    cfg.setdefault("side", {"type": "clock", "height": 360})
    if cfg.get("v", 1) < 3:
        names = {p.get("name", "").lower() for p in cfg["pages"]}
        for preset in preset_pages():
            if preset["name"].lower() not in names:
                cfg["pages"].append(preset)
        if cfg["side"].get("type", "clock") in ("clock", "weather"):
            cfg["side"]["type"] = "auto"
        cfg.setdefault("theme", "future")
        cfg.setdefault("auto_switch", True)
        cfg["v"] = 3  # continues to the v4 step below
    if cfg.get("v", 3) < 4:
        # The v3 Music page assumed Spotify; switch that one preset key to
        # Apple Music on Macs without Spotify. Keys you made yourself are untouched.
        if not has_spotify():
            for p in cfg["pages"]:
                for pos, k in list((p.get("keys") or {}).items()):
                    a = (k or {}).get("action") or {}
                    if k.get("glyph") == "spotify" and k.get("label") == "Spotify" \
                            and str(a.get("target", "")).endswith("Spotify.app"):
                        p["keys"][pos] = player_key()
        cfg["v"] = 4
    if cfg.get("v", 4) < 5:
        for p in cfg["pages"]:
            if p.get("name", "").lower() == "music":
                for extra in ("com.apple.Music", "com.spotify.client"):
                    if extra not in p.setdefault("apps", []):
                        p["apps"].append(extra)
        cfg["v"] = 5
    if cfg.get("v", 5) < 6:
        # Finder page (macOS). Skipped if there's already a page with that name.
        names = {p.get("name", "").lower() for p in cfg["pages"]}
        if IS_MAC and "finder" not in names:
            cfg["pages"].append(mac_preset("Finder"))
        cfg["v"] = 6
    if cfg.get("v", 6) < 7:
        # Xcode page (macOS). Xcode leaves the Coding page only if that page still has
        # the app list this program gave it; a list the user edited is left alone.
        if IS_MAC:
            names = {p.get("name", "").lower() for p in cfg["pages"]}
            if "xcode" not in names:
                cfg["pages"].append(mac_preset("Xcode"))
                for p in cfg["pages"]:
                    if p.get("name") == "Coding" and p.get("apps") == CODING_APPS_V6:
                        p["apps"] = [a for a in p["apps"] if a != "Xcode"]
        cfg["v"] = 7
    if cfg.get("v", 7) < 8:
        # Live tab key on the Browsing page (macOS), in place of "100%", only if that key
        # is still exactly the preset one.
        if IS_MAC:
            for p in cfg["pages"]:
                if p.get("name") == "Browsing" and (p.get("keys") or {}).get("12") == BROWSING_KEY12_V7:
                    p["keys"]["12"] = copy.deepcopy(TAB_KEY)
        cfg["v"] = 8
    if cfg.get("v", 8) < 9:
        # Idle seconds before a page picked on the deck returns to the front app's page.
        cfg.setdefault("return_after", 15)
        cfg["v"] = 9
    if cfg.get("v", 9) < 10:
        # Flight Simulator page (Windows). Skipped if there's already a page with that name.
        if IS_WIN and "flight" not in {p.get("name", "").lower() for p in cfg["pages"]}:
            cfg["pages"].append(copy.deepcopy(FLIGHT_PAGE))
        cfg["v"] = 10
    cfg.setdefault("theme", "future")
    cfg.setdefault("auto_switch", True)
    return cfg


def load_config(legacy_path=None) -> dict:
    os.makedirs(ICON_DIR, exist_ok=True)
    if not os.path.exists(CONFIG_PATH):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        if legacy_path and os.path.exists(legacy_path):
            try:
                with open(legacy_path) as f:
                    cfg = migrate(json.load(f))
                print(f"Imported {legacy_path}")
            except Exception as e:
                print(f"Couldn't import {legacy_path}: {e}")
        save_config(cfg)
    with open(CONFIG_PATH) as f:
        cfg = migrate(json.load(f))
    save_config(cfg)
    return cfg


def save_config(cfg: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)
