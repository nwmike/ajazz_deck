#!/usr/bin/env python3
"""
ajazz_deck.py v3 - open-source, context-aware driver + browser editor
for the Ajazz AKP153E. Tested on macOS; Windows 11 support is written but untested.
No vendor software needed.

Setup:   pip3 install hidapi pillow pynput psutil
Run:     python3 ajazz_deck.py
Edit:    open http://localhost:8765

New in v3
  * Pages switch automatically with the app in front (Browsing / Music / Coding
    presets are added once; edit or delete them freely).
  * Live keys: weather, now playing, CPU, memory, battery, clock.
  * Smart side strip: the current track while music plays, system status otherwise.
  * "Future" theme (dark HUD look) with a switch back to "Classic".

Settings live in one folder, independent of where this script is:
    macOS:   ~/Library/Application Support/AjazzDeck/
    Windows: %APPDATA%\\AjazzDeck\\
"""
import base64
import copy
import glob
import io
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote, quote

try:
    import hid
    from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageFilter
except ImportError:
    sys.exit("Missing dependencies: pip3 install hidapi pillow pynput psutil")
try:
    import psutil
except ImportError:
    psutil = None
    print("Tip: pip3 install psutil  (needed for CPU / memory / battery keys)")

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")
PORT = int(os.environ.get("AJAZZ_PORT", "8765"))
# --verbose (or AJAZZ_VERBOSE=1) logs every front-app change and automatic page switch.
VERBOSE = "--verbose" in sys.argv or os.environ.get("AJAZZ_VERBOSE", "") not in ("", "0")


def debug(msg):
    if VERBOSE:
        print(msg)

# ---------------------------------------------------------------- device facts
VENDOR_ID, PRODUCT_ID = 0x0300, 0x3010
PACKET_SIZE = 1024        # AKP153E needs 1024-byte packets
KEY_PX = 100              # measured: 100x100 fills a key
ROTATE = 90               # pre-rotation so images appear upright
SIDE_INDEX = 16           # side strip = one tall image at index 16
SIDE_W = 80
PREFIX = b"CRT\x00\x00"


def pos_to_hw(pos: int) -> int:
    """Reading-order position (1 = top-left) -> hardware key number."""
    row, col = divmod(pos - 1, 5)
    return (4 - col) * 3 + row + 1


HW_TO_POS = {pos_to_hw(p): p for p in range(1, 16)}

# ---------------------------------------------------------------- storage
if IS_WIN:
    DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AjazzDeck")
elif IS_MAC:
    DATA_DIR = os.path.expanduser("~/Library/Application Support/AjazzDeck")
else:
    DATA_DIR = os.path.expanduser("~/.config/AjazzDeck")
DATA_DIR = os.environ.get("AJAZZ_DATA", DATA_DIR)
ICON_DIR = os.path.join(DATA_DIR, "icons")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")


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
     "apps": ["Code", "Visual Studio Code", "Cursor", "Xcode", "Terminal", "iTerm2", "Ghostty",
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

def preset_pages():
    pages = copy.deepcopy(PRESET_PAGES)
    for p in pages:
        for pos, k in list(p["keys"].items()):
            if k == "PLAYER":
                p["keys"][pos] = player_key()
    return pages


DEFAULT_CONFIG = {
    "v": 5,
    "theme": "future",
    "auto_switch": True,
    "brightness": 70,
    "side": {"type": "auto", "height": 360, "color": "#05080f", "text": "", "image": ""},
    "pages": [{"name": "Home", "apps": [], "keys": {
        "1": {"glyph": "pencil", "label": "Editor", "color": "#818cf8", "action": {"type": "editor"}},
    }}] + preset_pages(),
}


def migrate(old: dict) -> dict:
    """Bring any older config up to v3 (adds presets once, never removes anything)."""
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


# ---------------------------------------------------------------- device I/O
class Deck:
    def __init__(self):
        entries = [d for d in hid.enumerate(VENDOR_ID, PRODUCT_ID)
                   if d.get("usage_page") == 0xFFA0]
        entries.sort(key=lambda d: d.get("usage") != 0x0001)
        last_err = None
        for e in entries:
            try:
                self.dev = hid.device()
                self.dev.open_path(e["path"])
                break
            except OSError as err:
                last_err = err
        else:
            raise OSError(f"deck not found or busy ({last_err})")
        self.lock = threading.Lock()

    def _send(self, payload: bytes):
        with self.lock:
            self.dev.write(b"\x00" + payload.ljust(PACKET_SIZE, b"\x00")[:PACKET_SIZE])

    def cmd(self, name: bytes, args: bytes = b""):
        self._send(PREFIX + name + args)

    def wake(self):            self.cmd(b"DIS")
    def flush(self):           self.cmd(b"STP")
    def heartbeat(self):       self.cmd(b"CONNECT")
    def brightness(self, pct): self.cmd(b"LIG", b"\x00\x00" + bytes([max(0, min(100, int(pct)))]))
    def clear(self, hw=0xFF):  self.cmd(b"CLE", b"\x00\x00\x00" + bytes([hw]))

    def set_image(self, hw: int, img: Image.Image, size=None):
        size = size or (KEY_PX, KEY_PX)
        img = img.convert("RGB").resize(size, Image.LANCZOS).rotate(ROTATE, expand=True)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        data = buf.getvalue()
        with self.lock:
            head = PREFIX + b"BAT" + len(data).to_bytes(4, "big") + bytes([hw])
            self.dev.write(b"\x00" + head.ljust(PACKET_SIZE, b"\x00"))
            for i in range(0, len(data), PACKET_SIZE):
                self.dev.write(b"\x00" + data[i:i + PACKET_SIZE].ljust(PACKET_SIZE, b"\x00"))

    def read_key(self, timeout_ms=100):
        data = bytes(self.dev.read(PACKET_SIZE, timeout_ms) or b"")
        if data.startswith(b"ACK") and len(data) > 10 and data[9] in HW_TO_POS:
            return HW_TO_POS[data[9]], data[10] == 1
        return None

    def close(self):
        try:
            self.dev.close()
        except Exception:
            pass


# ---------------------------------------------------------------- fonts & helpers
_font_cache = {}
FONT_BOLD = ["/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/SFNS.ttf",
             "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
FONT_COND = ["/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
             "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
             "/System/Library/Fonts/Avenir Next Condensed.ttc",
             "C:/Windows/Fonts/bahnschrift.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"] + FONT_BOLD


def font(size, cond=False):
    key = (size, cond)
    if key not in _font_cache:
        f = None
        for path in (FONT_COND if cond else FONT_BOLD):
            if os.path.exists(path):
                try:
                    f = ImageFont.truetype(path, size)
                    break
                except OSError:
                    continue
        _font_cache[key] = f or ImageFont.load_default()
    return _font_cache[key]


def _fit_text(d, text, max_w, start, cond=False):
    size = start
    while size > 8:
        f = font(size, cond)
        if max(d.textlength(line, font=f) for line in text.split("\n")) <= max_w:
            break
        size -= 2
    return size


def wrap(d, text, fnt, max_w, max_lines):
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
            while d.textlength(cur, font=fnt) > max_w and len(cur) > 1:
                cur = cur[:-1]
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while d.textlength(last + "…", font=fnt) > max_w and len(last) > 1:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def hex_rgb(h, default=(34, 211, 238)):
    """Any color Pillow understands ("#0af", "#00aaff", "00aaff", "red", "rgb(...)")
    as an (r, g, b) tuple; `default` if it isn't a color."""
    try:
        h = h.strip()
        if re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}", h):
            h = "#" + h
        return ImageColor.getrgb(h)[:3]
    except Exception:
        return default


def mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def accent_of(k):
    """Accent color for the Future theme: the key color, brightened if too dark."""
    c = hex_rgb(k.get("color") or "#22d3ee")
    lum = (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255
    if lum < 0.35:
        c = mix(c, (255, 255, 255), 0.55) if lum > 0.12 else (34, 211, 238)
    return c


def icon_path(name):
    return os.path.join(ICON_DIR, os.path.basename(name)) if name else ""


def fmt_time(sec):
    sec = max(0, int(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


# ---------------------------------------------------------------- network
def http_get(url, timeout=15) -> bytes:
    """GET a URL; falls back to system curl (python.org Python on macOS often
    lacks SSL certificates until 'Install Certificates' is run)."""
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ajazz-deck/3"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception as first:
        try:
            out = subprocess.run(["curl", "-fsSL", "--max-time", str(timeout), url],
                                 capture_output=True, timeout=timeout + 5)
            if out.returncode == 0:
                return out.stdout
        except Exception:
            pass
        raise first


# ---------------------------------------------------------------- icon library (Material Design Icons)
MDI_VER = "7.4.47"
MDI_URL = f"https://cdn.jsdelivr.net/npm/@mdi/font@{MDI_VER}"
MDI_DIR = os.path.join(DATA_DIR, "mdi")
MDI_TTF = os.path.join(MDI_DIR, "mdi.ttf")
MDI_NAMES = os.path.join(MDI_DIR, "names.json")
_mdi = {"names": None, "fonts": {}, "lock": threading.Lock()}


def mdi_names() -> dict:
    with _mdi["lock"]:
        if _mdi["names"] is not None:
            return _mdi["names"]
        try:
            if not (os.path.exists(MDI_TTF) and os.path.exists(MDI_NAMES)):
                os.makedirs(MDI_DIR, exist_ok=True)
                print("Downloading icon library (one time, ~1.5 MB)...")
                css = http_get(f"{MDI_URL}/css/materialdesignicons.css", 30).decode()
                names = {n: int(c, 16) for n, c in re.findall(
                    r'\.mdi-([a-z0-9-]+)::before\s*\{\s*content:\s*"\\([0-9A-Fa-f]+)"', css)}
                ttf = http_get(f"{MDI_URL}/fonts/materialdesignicons-webfont.ttf", 60)
                with open(MDI_TTF, "wb") as f:
                    f.write(ttf)
                with open(MDI_NAMES, "w") as f:
                    json.dump(names, f)
            with open(MDI_NAMES) as f:
                _mdi["names"] = json.load(f)
        except Exception as e:
            print(f"Icon library unavailable: {e}")
            _mdi["names"] = {}
        return _mdi["names"]


def glyph_font(size):
    f = _mdi["fonts"].get(size)
    if f is None:
        f = _mdi["fonts"][size] = ImageFont.truetype(MDI_TTF, size)
    return f


def draw_glyph(img, name, box, color="white", glow=None):
    """Draw MDI icon centered in box=(cx, cy, size). glow=(r,g,b) adds a soft halo."""
    cp = mdi_names().get(name)
    if cp is None:
        return False
    cx, cy, size = box
    if glow:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((cx, cy), chr(cp), font=glyph_font(size), fill=glow + (255,), anchor="mm")
        halo = layer.filter(ImageFilter.GaussianBlur(size / 11))
        img.paste(halo, (0, 0), halo)
        img.paste(halo, (0, 0), halo)
    ImageDraw.Draw(img).text((cx, cy), chr(cp), font=glyph_font(size), fill=color, anchor="mm")
    return True


# ---------------------------------------------------------------- live data
LIVE = {"cpu": None, "mem": None, "bat": None, "charging": False,
        "np": None, "front": "", "recent": []}
LIVE_LOCK = threading.Lock()


def live_get(key):
    with LIVE_LOCK:
        v = LIVE.get(key)
        return copy.deepcopy(v)


# -- weather (Open-Meteo, free, no key)
WMO = {
    0: ("weather-sunny", "weather-night", "Clear"),
    1: ("weather-partly-cloudy", "weather-night-partly-cloudy", "Mostly clear"),
    2: ("weather-partly-cloudy", "weather-night-partly-cloudy", "Partly cloudy"),
    3: ("weather-cloudy", "weather-cloudy", "Cloudy"),
    45: ("weather-fog", "weather-fog", "Fog"), 48: ("weather-fog", "weather-fog", "Fog"),
    51: ("weather-rainy", "weather-rainy", "Drizzle"), 53: ("weather-rainy", "weather-rainy", "Drizzle"),
    55: ("weather-rainy", "weather-rainy", "Drizzle"), 56: ("weather-rainy", "weather-rainy", "Icy drizzle"),
    57: ("weather-rainy", "weather-rainy", "Icy drizzle"),
    61: ("weather-rainy", "weather-rainy", "Light rain"), 63: ("weather-rainy", "weather-rainy", "Rain"),
    65: ("weather-pouring", "weather-pouring", "Heavy rain"), 66: ("weather-rainy", "weather-rainy", "Icy rain"),
    67: ("weather-pouring", "weather-pouring", "Icy rain"),
    71: ("weather-snowy", "weather-snowy", "Light snow"), 73: ("weather-snowy", "weather-snowy", "Snow"),
    75: ("weather-snowy-heavy", "weather-snowy-heavy", "Heavy snow"), 77: ("weather-snowy", "weather-snowy", "Snow"),
    80: ("weather-rainy", "weather-rainy", "Showers"), 81: ("weather-pouring", "weather-pouring", "Showers"),
    82: ("weather-pouring", "weather-pouring", "Downpour"),
    85: ("weather-snowy-heavy", "weather-snowy-heavy", "Snow showers"),
    86: ("weather-snowy-heavy", "weather-snowy-heavy", "Snow showers"),
    95: ("weather-lightning-rainy", "weather-lightning-rainy", "Storms"),
    96: ("weather-hail", "weather-hail", "Hail storm"), 99: ("weather-hail", "weather-hail", "Hail storm"),
}
WEATHER_EVERY = 600
_weather = {}
_wx_fail = {}
_weather_lock = threading.Lock()


def weather_key(live):
    return (round(float(live["lat"]), 3), round(float(live["lon"]), 3), live.get("units", "f"))


def fetch_weather(live) -> dict:
    lat, lon, units = weather_key(live)
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={lat}&longitude={lon}"
           "&current=temperature_2m,weather_code,is_day"
           "&daily=temperature_2m_max,temperature_2m_min&forecast_days=1&timezone=auto"
           + ("&temperature_unit=fahrenheit" if units == "f" else ""))
    j = json.loads(http_get(url))
    cur, day = j["current"], j["daily"]
    return {"temp": round(cur["temperature_2m"]), "code": int(cur["weather_code"]),
            "day": bool(cur.get("is_day", 1)), "hi": round(day["temperature_2m_max"][0]),
            "lo": round(day["temperature_2m_min"][0]), "t": time.time()}


def get_weather(live):
    if not live or live.get("lat") is None:
        return None
    with _weather_lock:
        return _weather.get(weather_key(live))


def geocode(q):
    j = json.loads(http_get("https://geocoding-api.open-meteo.com/v1/search"
                            f"?name={quote(q)}&count=6&language=en&format=json"))
    out = []
    for r in j.get("results") or []:
        parts = [r.get("name"), r.get("admin1"), r.get("country_code")]
        out.append({"name": ", ".join(p for p in parts if p),
                    "lat": r["latitude"], "lon": r["longitude"]})
    return out


def all_weather_lives(cfg):
    lives = []
    for p in cfg.get("pages", []):
        for k in (p.get("keys") or {}).values():
            lv = (k or {}).get("live")
            if lv and lv.get("type") == "weather" and lv.get("lat") is not None:
                lives.append(lv)
    lv = (cfg.get("side") or {}).get("live")
    if lv and lv.get("lat") is not None:
        lives.append(lv)
    return lives


# -- system, front app, now playing
_front_warned = [False]


def front_app() -> str:
    """Name of the app in front. On macOS also returns e.g. 'Music|com.apple.Music'."""
    try:
        if IS_MAC:
            asn = subprocess.run(["/usr/bin/lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
            name = bid = ""
            if asn:
                out = subprocess.run(["/usr/bin/lsappinfo", "info", asn],
                                     capture_output=True, text=True, timeout=2).stdout
                m = re.search(r'^\s*"([^"]+)"\s+ASN', out, re.M) or re.search(r'"LSDisplayName"="([^"]*)"', out)
                name = m.group(1) if m else ""
                m = re.search(r'bundleID="([^"]+)"', out)
                bid = m.group(1) if m else ""
            if not name:  # fallback (may ask once for permission to use System Events)
                name = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of '
                                       'first application process whose frontmost is true'],
                                      capture_output=True, text=True, timeout=3).stdout.strip()
            if not name and not _front_warned[0]:
                _front_warned[0] = True
                print("Couldn't tell which app is in front (lsappinfo returned nothing).")
            return f"{name}|{bid}" if bid else name
        elif IS_WIN and psutil:
            import ctypes
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return psutil.Process(pid.value).name().rsplit(".", 1)[0]
    except Exception:
        pass
    return ""


def _running(proc):
    try:
        return subprocess.run(["pgrep", "-x", proc], capture_output=True, timeout=2).returncode == 0
    except Exception:
        return False


def _np_app(app):
    # Only called when the app is running, so AppleScript never asks "Where is ...?"
    script = (f'tell application "{app}"\n'
              'if player state is playing or player state is paused then\n'
              'return (player state as string) & "|" & (name of current track) & "|" & '
              '(artist of current track) & "|" & (player position as string) & "|" & '
              '((duration of current track) as string)\n'
              'end if\nend tell\nreturn ""')
    try:
        out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=4).stdout.strip()
    except Exception:
        return None
    parts = out.split("|")
    if len(parts) < 5:
        return None
    num = lambda x: float(x.replace(",", ".")) if x else 0.0
    try:
        dur = num(parts[4])
        if app == "Spotify":
            dur /= 1000.0  # Spotify reports milliseconds
        return {"state": parts[0], "title": parts[1], "artist": parts[2],
                "pos": num(parts[3]), "dur": dur, "app": app, "t": time.time()}
    except ValueError:
        return None


def now_playing():
    """Spotify or Apple Music via AppleScript (macOS). Prefers whichever is playing."""
    if not IS_MAC:
        return None
    found = [r for r in (_np_app(a) for a in ("Spotify", "Music") if _running(a)) if r]
    found.sort(key=lambda r: r["state"] != "playing")
    return found[0] if found else None


# ---------------------------------------------------------------- key rendering
def gauge(img, frac, cx, cy, r, color, width=14, theme="future"):
    d = ImageDraw.Draw(img)
    box = [cx - r, cy - r, cx + r, cy + r]
    track = (40, 48, 64) if theme == "future" else (0, 0, 0)
    d.arc(box, 135, 405, fill=track if theme == "future" else mix(color, (0, 0, 0), 0.6), width=width)
    if frac is not None and frac > 0:
        d.arc(box, 135, 135 + 270 * max(0.0, min(1.0, frac)), fill=color, width=width)


def hud_frame(img, accent, pos=None):
    """The Future-theme key chrome: dim frame, bright corner brackets, key code."""
    S = img.width
    d = ImageDraw.Draw(img)
    dim = mix(accent, (5, 8, 15), 0.72)
    d.rounded_rectangle([5, 5, S - 6, S - 6], radius=14, outline=dim, width=2)
    L, w = 24, 4
    for (x, y, dx, dy) in [(5, 5, 1, 1), (S - 6, 5, -1, 1), (5, S - 6, 1, -1), (S - 6, S - 6, -1, -1)]:
        d.line([(x, y + dy * 12), (x, y + dy * (12 + L))], fill=accent, width=w)
        d.line([(x + dx * 12, y), (x + dx * (12 + L), y)], fill=accent, width=w)
    if pos:
        d.text((18, 16), f"{pos:02d}", font=font(18, True), fill=mix(accent, (5, 8, 15), 0.35))
    for i in range(3):
        d.rectangle([S - 46 + i * 10, 18, S - 40 + i * 10, 24], fill=mix(accent, (5, 8, 15), 0.3 + i * 0.2))


def render_live(k, theme, pos=None) -> Image.Image:
    S = 200
    live = k.get("live") or {}
    kind = live.get("type")
    future = theme == "future"
    acc = accent_of(k) if future else (255, 255, 255)
    bg = (5, 8, 15) if future else hex_rgb(k.get("color") or "#0c4a6e")
    img = Image.new("RGB", (S, S), bg)
    d = ImageDraw.Draw(img)
    if future:
        hud_frame(img, acc, pos)
    txt = (235, 240, 248)
    sub = mix(acc, (148, 163, 184), 0.5) if future else (203, 213, 225)
    glow = acc if future else None

    if kind == "weather":
        w = get_weather(live)
        if not w:
            draw_glyph(img, "weather-cloudy-clock", (S / 2, 80, 70), acc, glow)
            name = (live.get("name") or "Set a city").split(",")[0]
            d.text((S / 2, 150), name.upper() if future else name, font=font(_fit_text(d, name, S - 30, 26, future), future),
                   fill=sub, anchor="mm")
            return img
        day_icon, night_icon, _ = WMO.get(w["code"], ("weather-cloudy", "weather-cloudy", ""))
        draw_glyph(img, day_icon if w["day"] else night_icon, (S / 2, 58, 70), acc, glow)
        d.text((S / 2, 124), f"{w['temp']}°", font=font(64 if future else 58, future), fill=txt, anchor="mm")
        d.text((S / 2, 172), f"{w['hi']}° / {w['lo']}°", font=font(24, future), fill=sub, anchor="mm")
        return img

    if kind in ("cpu", "mem", "bat"):
        val = live_get(kind)
        label = {"cpu": "CPU", "mem": "MEM", "bat": "BAT"}[kind]
        frac = None if val is None else val / 100
        color = acc
        if kind == "bat" and val is not None and val < 20 and not live_get("charging"):
            color = (248, 113, 113)
        gauge(img, frac, S / 2, 106, 66, color, 14, theme)
        d.text((S / 2, 100), "--" if val is None else f"{round(val)}", font=font(54, future), fill=txt, anchor="mm")
        d.text((S / 2, 140), label, font=font(22, future), fill=sub, anchor="mm")
        if kind == "bat" and live_get("charging"):
            draw_glyph(img, "lightning-bolt", (S / 2, 178, 26), color)
        return img

    if kind == "clock":
        now = time.localtime()
        d.text((S / 2, 92), time.strftime("%H:%M", now), font=font(64 if future else 54, future), fill=txt, anchor="mm")
        d.text((S / 2, 148), time.strftime("%a %d %b", now).upper() if future else time.strftime("%a %d %b", now),
               font=font(24, future), fill=sub, anchor="mm")
        return img

    if kind == "nowplaying":
        np = live_get("np")
        if not np:
            draw_glyph(img, "music-note-off-outline", (S / 2, 84, 70), mix(acc, (5, 8, 15), 0.4) if future else (148, 163, 184))
            d.text((S / 2, 150), "NO AUDIO" if future else "Nothing playing", font=font(24, future), fill=sub, anchor="mm")
            return img
        playing = np["state"] == "playing"
        draw_glyph(img, "music-note" if playing else "pause", (S / 2, 46, 44), acc, glow)
        f = font(26, future)
        lines = wrap(d, np["title"], f, S - 30, 2)
        y = 96 if len(lines) == 1 else 84
        for i, line in enumerate(lines):
            d.text((S / 2, y + i * 28), line, font=f, fill=txt, anchor="mm")
        art = wrap(d, np["artist"], font(19, future), S - 30, 1)
        d.text((S / 2, 148), art[0] if art else "", font=font(19, future), fill=sub, anchor="mm")
        if np.get("dur"):
            pos_s = np["pos"] + ((time.time() - np["t"]) if playing else 0)
            frac = max(0.0, min(1.0, pos_s / np["dur"]))
            d.rounded_rectangle([24, 172, S - 24, 178], radius=3, fill=(40, 48, 64) if future else mix(bg, (0, 0, 0), 0.4))
            d.rounded_rectangle([24, 172, 24 + (S - 48) * frac, 178], radius=3, fill=acc)
        return img

    d.text((S / 2, S / 2), "?", font=font(48), fill=txt, anchor="mm")
    return img


_render_errors = set()


def _error_tile(size, what, err):
    """Shown instead of a key/strip that failed to render, so one bad entry in
    config.json can't take the whole deck down. Logs each distinct error once."""
    msg = f"{what}: {type(err).__name__}: {err}"
    if msg not in _render_errors:
        _render_errors.add(msg)
        print(f"Render error, {msg}")
    img = Image.new("RGB", size, (60, 10, 10))
    d = ImageDraw.Draw(img)
    d.text((size[0] / 2, size[1] / 2), "!", font=font(min(size) // 3), fill=(248, 113, 113), anchor="mm")
    return img


def render_key(k: dict, theme="future", pos=None) -> Image.Image:
    """Render a key at 200x200 (sent to the deck at 100x100)."""
    try:
        return _render_key(k, theme, pos)
    except Exception as e:
        return _error_tile((200, 200), f"key {pos}", e)


def render_side(side: dict, theme="future", page_name="") -> Image.Image:
    try:
        return _render_side(side, theme, page_name)
    except Exception as e:
        try:
            h = int((side or {}).get("height", 360))
        except (TypeError, ValueError):
            h = 360
        return _error_tile((SIDE_W, h), "side strip", e)


def _render_key(k: dict, theme="future", pos=None) -> Image.Image:
    S = 200
    k = k or {}
    if k.get("live"):
        return render_live(k, theme, pos)
    future = theme == "future"
    label = k.get("label", "")
    ip = icon_path(k.get("icon"))
    icon = None
    if ip and os.path.exists(ip):
        try:
            icon = Image.open(ip).convert("RGBA")
        except OSError:
            icon = None
    has_glyph = icon is None and k.get("glyph") and mdi_names().get(k["glyph"])
    show_label = bool(label) and k.get("show_label", True)

    if future:
        acc = accent_of(k)
        img = Image.new("RGB", (S, S), (5, 8, 15))
        hud_frame(img, acc, pos)
        d = ImageDraw.Draw(img)
        if k.get("glyph_color") and has_glyph:
            gcol = hex_rgb(k["glyph_color"])
        else:
            gcol = mix(acc, (255, 255, 255), 0.25)
        if icon is not None:
            area = 104 if show_label else 130
            icon.thumbnail((area, area), Image.LANCZOS)
            cy = 88 if show_label else S // 2
            img.paste(icon, ((S - icon.width) // 2, cy - icon.height // 2), icon)
        elif has_glyph:
            draw_glyph(img, k["glyph"], (S / 2, 88 if show_label else S / 2, 92 if show_label else 120), gcol, acc)
        elif label:
            text = label.upper()
            longest = max(len(l) for l in text.split("\n"))
            size = _fit_text(d, text, S - 36, 64 if longest <= 5 else 48, True)
            d.multiline_text((S / 2, S / 2 + 4), text, font=font(size, True), fill=mix(acc, (255, 255, 255), 0.35),
                             anchor="mm", align="center", spacing=4)
            return img
        if show_label and (icon is not None or has_glyph):
            text = label.upper()
            size = _fit_text(d, text, S - 40, 30, True)
            d.text((S / 2, 164), text, font=font(size, True), fill=(226, 232, 240), anchor="mm")
        return img

    # classic theme
    img = Image.new("RGB", (S, S), hex_rgb(k.get("color") or "#111827", (17, 24, 39)))
    d = ImageDraw.Draw(img)
    gcol = hex_rgb(k.get("glyph_color") or "#ffffff", (255, 255, 255))
    if icon is not None:
        area = 140 if show_label else 176
        icon.thumbnail((area, area), Image.LANCZOS)
        y = 12 if show_label else (S - icon.height) // 2
        img.paste(icon, ((S - icon.width) // 2, y), icon)
    elif has_glyph:
        draw_glyph(img, k["glyph"], (S / 2, 80 if show_label else S / 2, 112 if show_label else 150), gcol)
    elif label:
        longest = max(len(l) for l in label.split("\n"))
        start = 64 if longest <= 4 else 48 if longest <= 7 else 40
        size = _fit_text(d, label, S - 20, start)
        d.multiline_text((S / 2, S / 2), label, font=font(size), fill="white",
                         anchor="mm", align="center", spacing=6)
        return img
    if show_label and (icon is not None or has_glyph):
        size = _fit_text(d, label, S - 16, 30)
        d.text((S / 2, S - 26), label, font=font(size), fill="white", anchor="mm")
    return img


# ---------------------------------------------------------------- side strip
def meter(d, x, y, w, label, val, color, future):
    """Labeled horizontal segmented meter (side strip)."""
    d.text((x, y), label, font=font(14, future), fill=(148, 163, 184), anchor="lm")
    d.text((x + w, y), "--" if val is None else f"{round(val)}%", font=font(14, future), fill=(226, 232, 240), anchor="rm")
    segs, gap = 10, 2
    sw = (w - gap * (segs - 1)) / segs
    lit = 0 if val is None else round(val / 100 * segs)
    for i in range(segs):
        x0 = x + i * (sw + gap)
        c = color if i < lit else (30, 38, 52)
        d.rectangle([x0, y + 10, x0 + sw, y + 18], fill=c)


def _render_side(side: dict, theme="future", page_name="") -> Image.Image:
    W, H = SIDE_W, int(side.get("height", 360))
    future = theme == "future"
    bg = hex_rgb(side.get("color") or ("#05080f" if future else "#0f172a"))
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    kind = side.get("type", "clock")
    acc = (34, 211, 238)
    sub = (148, 163, 184)
    now = time.localtime()

    if kind == "image" and side.get("image"):
        p = icon_path(side["image"])
        if os.path.exists(p):
            return Image.open(p).convert("RGB").resize((W, H), Image.LANCZOS)
        return img
    if kind == "text":
        t = side.get("text", "")
        if t:
            size = _fit_text(d, t, W - 8, 22, future)
            d.multiline_text((W / 2, H / 2), t, font=font(size, future), fill="white", anchor="mm", align="center", spacing=10)
        return img
    if kind == "clock":
        d.text((W / 2, H * 0.30), time.strftime("%H", now), font=font(44, future), fill="white", anchor="mm")
        d.text((W / 2, H * 0.45), time.strftime("%M", now), font=font(44, future), fill="white", anchor="mm")
        d.text((W / 2, H * 0.62), time.strftime("%a", now), font=font(20, future), fill=sub, anchor="mm")
        d.text((W / 2, H * 0.70), time.strftime("%b %d", now), font=font(16, future), fill=sub, anchor="mm")
        return img

    # "weather" (clock + weather) and "auto" (smart) share a header
    y = 26
    hm, dt = time.strftime("%H:%M", now), time.strftime("%a %d %b", now).upper()
    d.text((W / 2, y), hm, font=font(_fit_text(d, hm, W - 8, 32, future), future), fill="white", anchor="mm")
    d.text((W / 2, y + 26), dt, font=font(_fit_text(d, dt, W - 8, 13, future), future), fill=sub, anchor="mm")
    if future and page_name and kind == "auto":
        pn = page_name.upper()
        d.text((W / 2, y + 44), pn, font=font(_fit_text(d, pn, W - 8, 12, True), True), fill=acc, anchor="mm")
    y = 82
    d.line([(10, y), (W - 10, y)], fill=(40, 48, 64), width=2)
    y += 14

    np = live_get("np") if kind == "auto" else None
    if np and np.get("state") == "playing" or (np and kind == "auto" and page_name.lower() == "music"):
        g = (52, 211, 153)
        tag = "NOW PLAYING" if np["state"] == "playing" else "PAUSED"
        d.text((W / 2, y + 4), tag, font=font(_fit_text(d, tag, W - 6, 12, True), True), fill=g, anchor="mm")
        draw_glyph(img, "music-note" if np["state"] == "playing" else "pause", (W / 2, y + 40, 40), g, g if future else None)
        y += 72
        longest = max((np["title"] or " ").split(), key=len)
        f = font(max(12, min(16, _fit_text(d, longest, W - 8, 16, future))), future)
        for line in wrap(d, np["title"], f, W - 8, 6):
            d.text((W / 2, y), line, font=f, fill="white", anchor="mm")
            y += 19
        y += 4
        for line in wrap(d, np["artist"], font(14, future), W - 10, 2):
            d.text((W / 2, y), line, font=font(14, future), fill=sub, anchor="mm")
            y += 17
        if np.get("dur"):
            pos_s = np["pos"] + ((time.time() - np["t"]) if np["state"] == "playing" else 0)
            frac = max(0.0, min(1.0, pos_s / np["dur"]))
            by = H - 40
            d.rounded_rectangle([10, by, W - 10, by + 6], radius=3, fill=(30, 38, 52))
            d.rounded_rectangle([10, by, 10 + (W - 20) * frac, by + 6], radius=3, fill=g)
            t = f"{fmt_time(pos_s)} / {fmt_time(np['dur'])}"
            d.text((W / 2, by + 20), t, font=font(_fit_text(d, t, W - 8, 13, future), future), fill=sub, anchor="mm")
        return img

    live = side.get("live") or {}
    w = get_weather(live)
    if live.get("lat") is not None:
        if w:
            day_icon, night_icon, words = WMO.get(w["code"], ("weather-cloudy", "weather-cloudy", ""))
            draw_glyph(img, day_icon if w["day"] else night_icon, (W / 2, y + 26, 50), acc if future else "white",
                       acc if future else None)
            d.text((W / 2, y + 74), f"{w['temp']}°", font=font(34, future), fill="white", anchor="mm")
            d.text((W / 2, y + 100), words, font=font(_fit_text(d, words, W - 6, 14, future), future), fill=sub, anchor="mm")
            d.text((W / 2, y + 118), f"H{w['hi']}° L{w['lo']}°", font=font(13, future), fill=sub, anchor="mm")
        else:
            d.text((W / 2, y + 50), "…", font=font(30), fill="white", anchor="mm")
        y += 140
    if kind == "auto":
        d.line([(10, y), (W - 10, y)], fill=(40, 48, 64), width=2)
        y += 16
        meter(d, 10, y, W - 20, "CPU", live_get("cpu"), acc, future)
        y += 34
        meter(d, 10, y, W - 20, "MEM", live_get("mem"), (167, 139, 250), future)
        bat = live_get("bat")
        if bat is not None:
            y += 34
            low = bat < 20 and not live_get("charging")
            meter(d, 10, y, W - 20, "BAT" + (" +" if live_get("charging") else ""), bat,
                  (248, 113, 113) if low else (52, 211, 153), future)
    if live.get("name"):
        city = live["name"].split(",")[0]
        d.text((W / 2, H - 14), city.upper() if future else city, font=font(_fit_text(d, city, W - 6, 13, future), future),
               fill=(100, 116, 139), anchor="mm")
    return img


# ---------------------------------------------------------------- app discovery
def list_apps():
    apps = []
    if IS_MAC:
        pats = ["/Applications/*.app", "/Applications/*/*.app",
                "/System/Applications/*.app", "/System/Applications/Utilities/*.app",
                os.path.expanduser("~/Applications/*.app")]
        for pat in pats:
            for p in glob.glob(pat):
                apps.append({"name": os.path.basename(p)[:-4], "path": p})
    elif IS_WIN:
        roots = [os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs"),
                 os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")]
        for r in roots:
            for p in glob.glob(os.path.join(r, "**", "*.lnk"), recursive=True):
                n = os.path.basename(p)[:-4]
                if "uninstall" not in n.lower():
                    apps.append({"name": n, "path": p})
    seen, out = set(), []
    for a in sorted(apps, key=lambda a: a["name"].lower()):
        if a["name"].lower() not in seen:
            seen.add(a["name"].lower())
            out.append(a)
    return out


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_") or "icon"


def app_icon(app_path: str):
    """Extract an app's icon to ICON_DIR. Returns file name or None."""
    out_name = safe_name(os.path.basename(app_path).rsplit(".", 1)[0]) + ".png"
    out = os.path.join(ICON_DIR, out_name)
    if IS_MAC and app_path.endswith(".app"):
        try:
            with open(os.path.join(app_path, "Contents", "Info.plist"), "rb") as f:
                info = plistlib.load(f)
            name = info.get("CFBundleIconFile") or ""
            if name:
                if not name.endswith(".icns"):
                    name += ".icns"
                icns = os.path.join(app_path, "Contents", "Resources", name)
                if os.path.exists(icns):
                    subprocess.run(["sips", "-s", "format", "png", "-Z", "256", icns, "--out", out],
                                   capture_output=True, timeout=15)
        except Exception:
            pass
        if not os.path.exists(out):
            tmp = tempfile.mkdtemp()
            try:
                subprocess.run(["qlmanage", "-t", "-s", "256", "-o", tmp, app_path],
                               capture_output=True, timeout=15)
                pngs = glob.glob(os.path.join(tmp, "*.png"))
                if pngs:
                    shutil.move(pngs[0], out)
            except Exception:
                pass
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    elif IS_WIN:
        try:
            q = app_path.replace("'", "''")
            o = out.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Drawing;"
                  f"$i=[System.Drawing.Icon]::ExtractAssociatedIcon('{q}');"
                  f"$i.ToBitmap().Save('{o}',[System.Drawing.Imaging.ImageFormat]::Png)")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=15)
        except Exception:
            pass
    return out_name if os.path.exists(out) else None


# ---------------------------------------------------------------- actions
_kb = None
MEDIA = {"mute": "media_volume_mute", "volup": "media_volume_up", "voldown": "media_volume_down",
         "play": "media_play_pause", "next": "media_next", "prev": "media_previous"}


def _keyboard():
    global _kb
    if _kb is None:
        from pynput.keyboard import Controller
        _kb = Controller()
    return _kb


def _parse_combo(combo: str):
    from pynput.keyboard import Key
    names = {"cmd": Key.cmd, "command": Key.cmd, "win": Key.cmd, "meta": Key.cmd,
             "ctrl": Key.ctrl, "control": Key.ctrl, "alt": Key.alt, "option": Key.alt,
             "opt": Key.alt, "shift": Key.shift, "enter": Key.enter, "return": Key.enter,
             "tab": Key.tab, "esc": Key.esc, "escape": Key.esc, "space": Key.space,
             "backspace": Key.backspace, "delete": Key.delete, "up": Key.up, "down": Key.down,
             "left": Key.left, "right": Key.right, "home": Key.home, "end": Key.end,
             "pageup": Key.page_up, "pagedown": Key.page_down}
    for k, v in MEDIA.items():
        names[k] = getattr(Key, v)
    for i in range(1, 21):
        names[f"f{i}"] = getattr(Key, f"f{i}")
    if IS_WIN:  # Mac-style presets work on Windows too: cmd -> ctrl
        names["cmd"] = names["command"] = Key.ctrl
    parts = [p for p in re.split(r"\+(?!$)", combo.lower()) if p]
    return [names.get(p.strip(), p.strip()) for p in parts]


def run_action(action: dict, state=None):
    if not action:
        return
    kind = action.get("type")
    try:
        if kind == "open":
            target = action.get("target", "")
            if re.match(r"^[a-z][a-z0-9+.-]*://", target):
                webbrowser.open(target)
            elif IS_MAC:
                subprocess.Popen(["open", target])
            elif IS_WIN:
                os.startfile(target)
            else:
                subprocess.Popen(["xdg-open", target])
        elif kind == "shell":
            subprocess.Popen(action.get("command", ""), shell=True)
        elif kind == "keys":
            kb, keys = _keyboard(), _parse_combo(action.get("combo", ""))
            for k in keys:
                kb.press(k)
            for k in reversed(keys):
                kb.release(k)
        elif kind == "text":
            _keyboard().type(action.get("text", ""))
        elif kind == "page" and state:
            state.go_page(action.get("page", 0), manual=True)
        elif kind == "editor":
            webbrowser.open(f"http://localhost:{PORT}")
    except Exception as e:
        print(f"  action failed: {e}")


# ---------------------------------------------------------------- shared state
class State:
    def __init__(self, cfg):
        self.lock = threading.Lock()
        self.cfg = cfg
        self.page = 0
        self.dirty = True         # full repaint needed
        self.live_dirty = False   # only live keys / side strip
        self.version = 1          # config / page changes
        self.live_version = 0     # live data changes (previews only)
        self.connected = False

    def set_config(self, cfg):
        with self.lock:
            self.cfg = migrate(cfg)
            self.page = min(self.page, len(self.cfg["pages"]) - 1)
            save_config(self.cfg)
            self.dirty = True
            self.version += 1

    def go_page(self, page, manual=False):
        with self.lock:
            n = len(self.cfg["pages"])
            if page == "next":
                page = (self.page + 1) % n
            elif page == "prev":
                page = (self.page - 1) % n
            page = max(0, min(int(page), n - 1))
            if page != self.page:
                self.page = page
                self.dirty = True
                self.version += 1

    def page_for_app(self, app):
        ids = {x.lower() for x in app.split("|") if x}   # display name and bundle id
        for i, p in enumerate(self.cfg["pages"]):
            for name in p.get("apps") or []:
                if name and name.lower() in ids:
                    return i
        return None

    def on_front_app(self, app):
        if not app:
            return
        display = app.split("|")[0]
        debug(f"Front app: {app}")
        with LIVE_LOCK:
            LIVE["front"] = display
            rec = [x for x in LIVE["recent"] if x != display]
            LIVE["recent"] = ([display] + rec)[:10]
        with self.lock:
            if not self.cfg.get("auto_switch", True):
                return
            target = self.page_for_app(app)
            cur_is_auto = bool(self.cfg["pages"][self.page].get("apps"))
        if target is not None:
            debug(f"  -> page {self.cfg['pages'][target].get('name')}")
            self.go_page(target)
        elif cur_is_auto:
            debug("  -> home")
            self.go_page(0)

    def keys(self, page=None):
        p = self.page if page is None else page
        return self.cfg["pages"][p].get("keys", {})


def live_loop(state):
    """Front app every 1 s, system stats every 3 s, now playing every 2 s, weather every 10 min."""
    last_front, t_sys, t_np, t_wx = None, 0, 0, 0
    if psutil:
        psutil.cpu_percent(None)
    while True:
        now = time.time()
        changed = False
        app = front_app()
        if app and app != last_front:
            last_front = app
            state.on_front_app(app)
        if psutil and now - t_sys >= 3:
            t_sys = now
            try:
                cpu = psutil.cpu_percent(None)
                mem = psutil.virtual_memory().percent
                b = psutil.sensors_battery()
                with LIVE_LOCK:
                    LIVE["cpu"], LIVE["mem"] = cpu, mem
                    LIVE["bat"] = b.percent if b else None
                    LIVE["charging"] = bool(b and b.power_plugged)
                changed = True
            except Exception:
                pass
        if now - t_np >= 2:
            t_np = now
            np = now_playing()
            with LIVE_LOCK:
                old = LIVE["np"]
                LIVE["np"] = np
            if np or old:
                changed = True
        if now - t_wx >= 5:
            t_wx = now
            with state.lock:
                lives = all_weather_lives(state.cfg)
            for lv in lives:
                key = weather_key(lv)
                with _weather_lock:
                    cur = _weather.get(key)
                if cur and now - cur["t"] < WEATHER_EVERY:
                    continue
                if not cur and now - _wx_fail.get(key, 0) < 120:
                    continue
                try:
                    data = fetch_weather(lv)
                    with _weather_lock:
                        _weather[key] = data
                    changed = True
                except Exception as e:
                    print(f"Weather for {lv.get('name')}: {e}")
                    with _weather_lock:
                        if cur:  # keep showing old data, retry in ~2 minutes
                            cur["t"] = now - WEATHER_EVERY + 120
                    _wx_fail[key] = now
        if changed:
            with state.lock:
                state.live_dirty = True
                state.live_version += 1
        time.sleep(1)


# ---------------------------------------------------------------- web editor
class Handler(BaseHTTPRequestHandler):
    state: State = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _png(self, img):
        buf = io.BytesIO()
        img.save(buf, "PNG")
        self._send(200, buf.getvalue(), "image/png")

    def _json(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def _local_only(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        if host not in ("localhost", "127.0.0.1"):
            return False
        if origin and urlparse(origin).hostname not in ("localhost", "127.0.0.1"):
            return False
        return True

    def do_GET(self):
        if not self._local_only():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        st = self.state
        if u.path == "/":
            return self._send(200, EDITOR_HTML, "text/html; charset=utf-8")
        if u.path == "/api/state":
            with st.lock:
                body = {"config": st.cfg, "page": st.page, "version": st.version,
                        "live_version": st.live_version,
                        "connected": st.connected, "platform": sys.platform}
            with LIVE_LOCK:
                body["front"] = LIVE["front"]
                body["recent"] = list(LIVE["recent"])
                body["np"] = LIVE["np"]
            body["psutil"] = psutil is not None
            return self._send(200, body)
        if u.path == "/api/apps":
            return self._send(200, list_apps())
        if u.path == "/mdi.ttf":
            mdi_names()
            if os.path.exists(MDI_TTF):
                with open(MDI_TTF, "rb") as f:
                    return self._send(200, f.read(), "font/ttf")
            return self._send(404, {"error": "icon library unavailable"})
        if u.path == "/api/glyphs":
            words = q.get("q", "").lower().split()
            names = mdi_names()
            hits = [n for n in names if all(w in n for w in words)] if words else []
            hits.sort(key=lambda n: (not n.startswith(words[0]) if words else 0, len(n)))
            return self._send(200, [[n, names[n]] for n in hits[:120]])
        if u.path == "/api/geocode":
            try:
                return self._send(200, geocode(q.get("q", "")))
            except Exception as e:
                return self._send(502, {"error": str(e)})
        if u.path == "/api/icons":
            files = sorted(os.listdir(ICON_DIR)) if os.path.isdir(ICON_DIR) else []
            return self._send(200, [f for f in files if f.lower().endswith((".png", ".jpg", ".jpeg"))])
        if u.path.startswith("/icons/"):
            p = icon_path(unquote(u.path[7:]))
            if os.path.exists(p):
                with open(p, "rb") as f:
                    return self._send(200, f.read(), "image/png")
            return self._send(404, {"error": "no icon"})
        if u.path == "/preview/key":
            with st.lock:
                theme = st.cfg.get("theme", "future")
                pg = min(int(q.get("page", 0)), len(st.cfg["pages"]) - 1)
                k = copy.deepcopy(st.cfg["pages"][pg].get("keys", {}).get(q.get("pos", "1")))
            if not k:
                img = Image.new("RGB", (200, 200), (5, 8, 15) if theme == "future" else (13, 17, 23))
            else:
                img = render_key(k, theme, int(q.get("pos", 1)))
            return self._png(img.resize((120, 120), Image.LANCZOS))
        if u.path == "/preview/side":
            with st.lock:
                side = copy.deepcopy(st.cfg.get("side", {}))
                theme = st.cfg.get("theme", "future")
                pg = min(int(q.get("page", st.page)), len(st.cfg["pages"]) - 1)
                name = st.cfg["pages"][pg].get("name", "")
            return self._png(render_side(side, theme, name))
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local_only():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        st = self.state
        try:
            body = self._json()
        except Exception:
            return self._send(400, {"error": "bad json"})
        if u.path == "/api/config":
            st.set_config(body["config"])
            return self._send(200, {"ok": True, "version": st.version})
        if u.path == "/api/page":
            st.go_page(body.get("page", 0), manual=True)
            return self._send(200, {"ok": True})
        if u.path == "/api/test":
            threading.Thread(target=run_action, args=(body.get("action"), st), daemon=True).start()
            return self._send(200, {"ok": True})
        if u.path == "/api/icon":
            try:
                raw = base64.b64decode(body["data"].split(",", 1)[-1])
                img = Image.open(io.BytesIO(raw)).convert("RGBA")
                img.thumbnail((256, 256), Image.LANCZOS)
                name = safe_name(os.path.splitext(body.get("name", "icon"))[0]) + ".png"
                img.save(os.path.join(ICON_DIR, name), "PNG")
                return self._send(200, {"file": name})
            except Exception as e:
                return self._send(400, {"error": f"not an image: {e}"})
        if u.path == "/api/appicon":
            name = app_icon(body.get("path", ""))
            return self._send(200 if name else 404, {"file": name})
        return self._send(404, {"error": "not found"})


def start_server(state):
    Handler.state = state
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Editor: http://localhost:{PORT}")
    return srv


# ---------------------------------------------------------------- device loop
def snapshot(state):
    with state.lock:
        cfg = copy.deepcopy(state.cfg)
        page = state.page
    return cfg, page, cfg.get("theme", "future")


def paint(deck, state):
    with state.lock:
        state.dirty = False
        state.live_dirty = False
    cfg, page, theme = snapshot(state)
    deck.brightness(cfg.get("brightness", 70))
    deck.clear()
    keys = cfg["pages"][page].get("keys", {})
    for pos in range(1, 16):
        k = keys.get(str(pos))
        if k:
            deck.set_image(pos_to_hw(pos), render_key(k, theme, pos))
    paint_side(deck, cfg, page, theme)
    deck.flush()


def paint_side(deck, cfg, page, theme, flush=False):
    side = cfg.get("side") or {}
    if side.get("type", "clock") == "none":
        return
    img = render_side(side, theme, cfg["pages"][page].get("name", ""))
    deck.set_image(SIDE_INDEX, img, size=img.size)
    if flush:
        deck.flush()


def paint_live(deck, state):
    """Redraw only live keys and the side strip, without clearing (no flicker)."""
    with state.lock:
        state.live_dirty = False
    cfg, page, theme = snapshot(state)
    for pos, k in (cfg["pages"][page].get("keys") or {}).items():
        if (k or {}).get("live"):
            deck.set_image(pos_to_hw(int(pos)), render_key(k, theme, int(pos)))
    if (cfg.get("side") or {}).get("type") in ("auto", "weather", "clock"):
        paint_side(deck, cfg, page, theme)
    deck.flush()


def flash(deck, pos, k, theme):
    img = render_key(k, theme, pos).convert("RGB")
    if theme == "future":
        over = Image.new("RGB", img.size, accent_of(k))
        img = Image.blend(img, over, 0.35)
    else:
        img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), 0.55)
    deck.set_image(pos_to_hw(pos), img)
    deck.flush()


RECONNECT_EVERY = 3  # seconds between attempts to open the deck


def device_loop(state):
    last_wait = None
    while True:
        try:
            deck = Deck()
        except OSError as e:
            state.connected = False
            if str(e) != last_wait:   # log only when the reason changes
                last_wait = str(e)
                print(f"Waiting for deck... ({e})")
            time.sleep(RECONNECT_EVERY)
            continue
        last_wait = None
        print("Deck connected.")
        state.connected = True
        state.dirty = True
        try:
            deck.wake()
            last_beat, last_minute = time.time(), time.strftime("%H%M")
            mtime = os.path.getmtime(CONFIG_PATH)
            pressed = {}
            while True:
                if state.dirty:
                    paint(deck, state)
                elif state.live_dirty:
                    paint_live(deck, state)
                ev = deck.read_key(100)
                if ev:
                    pos, down = ev
                    cfg, page, theme = snapshot(state)
                    k = cfg["pages"][page].get("keys", {}).get(str(pos))
                    if k and down:
                        flash(deck, pos, k, theme)
                        pressed[pos] = (k, theme)
                        threading.Thread(target=run_action, args=(k.get("action"), state), daemon=True).start()
                    elif not down and pos in pressed:
                        # Restore the key from the page showing NOW. If the press
                        # switched pages, that's the new page's key, not the one
                        # that was pressed (this was the "wrong key after switching" bug).
                        pressed.pop(pos)
                        time.sleep(0.03)
                        if state.dirty:
                            paint(deck, state)
                        else:
                            cfg, page, theme = snapshot(state)
                            cur = cfg["pages"][page].get("keys", {}).get(str(pos))
                            if cur:
                                deck.set_image(pos_to_hw(pos), render_key(cur, theme, pos))
                            else:
                                deck.clear(pos_to_hw(pos))
                            deck.flush()
                now = time.time()
                if now - last_beat > 10:
                    deck.heartbeat()
                    last_beat = now
                if time.strftime("%H%M") != last_minute:
                    last_minute = time.strftime("%H%M")
                    with state.lock:
                        state.live_dirty = True
                try:
                    m = os.path.getmtime(CONFIG_PATH)
                    if m != mtime:
                        mtime = m
                        with open(CONFIG_PATH) as f:
                            new = migrate(json.load(f))
                        with state.lock:
                            if new != state.cfg:
                                state.cfg = new
                                state.page = min(state.page, len(new["pages"]) - 1)
                                state.dirty = True
                                state.version += 1
                except (OSError, json.JSONDecodeError):
                    pass
        except OSError as e:
            state.connected = False
            print(f"Deck disconnected ({e}). Reconnecting...")
            deck.close()
            time.sleep(2)


EDITOR_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ajazz Deck</title>
<style>
:root{--bg:#070a10;--panel:#0f1520;--line:#1f2a3b;--text:#e5e9f0;--mute:#8492a8;--acc:#22d3ee;--warn:#f59e0b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header{display:flex;align-items:center;gap:18px;padding:12px 22px;border-bottom:1px solid var(--line);flex-wrap:wrap}
header h1{font-size:15px;margin:0;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
.dot{width:8px;height:8px;border-radius:50%;background:#ef4444;display:inline-block;margin-right:6px}
.dot.on{background:#22c55e;box-shadow:0 0 8px #22c55e}
.status{color:var(--mute);font-size:12.5px}
.status b{color:var(--text);font-weight:600}
.spacer{flex:1}
main{display:grid;grid-template-columns:auto minmax(330px,390px);gap:24px;padding:20px 22px;align-items:start}
.tabs{display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap;align-items:center}
.tab{padding:6px 12px;border-radius:8px;background:var(--panel);border:1px solid var(--line);cursor:pointer;color:var(--mute);display:flex;gap:6px;align-items:center}
.tab.on{color:var(--text);border-color:var(--acc);background:#0d2230}
.tab .ondeck{width:6px;height:6px;border-radius:50%;background:#22c55e;box-shadow:0 0 6px #22c55e}
.tab .auto{font-size:10px;color:var(--acc);border:1px solid #155e75;border-radius:4px;padding:0 4px}
.deck{background:#e9e6df;border-radius:22px;padding:26px 26px 34px;display:flex;gap:16px;box-shadow:0 20px 50px #0009;width:max-content}
.grid{display:grid;grid-template-columns:repeat(5,104px);gap:14px}
.key{width:104px;height:104px;border-radius:12px;background:#05080f;border:3px solid #1f2430;overflow:hidden;cursor:pointer;position:relative}
.key img{width:100%;height:100%;display:block;pointer-events:none}
.key.sel{border-color:var(--acc);box-shadow:0 0 0 3px #22d3ee44}
.key.over{border-color:var(--warn)}
.side{width:62px;border-radius:8px;background:#05080f;border:3px solid #1f2430;overflow:hidden;cursor:pointer;align-self:stretch}
.side img{width:100%;height:100%;object-fit:fill;display:block}
.side.sel{border-color:var(--acc)}
.hint{color:var(--mute);font-size:12.5px;margin-top:10px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px}
.panel h2{font-size:13px;margin:0 0 12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase}
label{display:block;font-size:12px;color:var(--mute);margin:12px 0 5px}
input[type=text],select,textarea{width:100%;background:#080d16;border:1px solid var(--line);color:var(--text);border-radius:8px;padding:8px 10px;font:inherit}
textarea{min-height:60px;resize:vertical}
.row{display:flex;gap:8px;align-items:center}
.row>*{flex:1}
button{background:#152033;border:1px solid var(--line);color:var(--text);border-radius:8px;padding:7px 12px;font:inherit;cursor:pointer}
button:hover{border-color:#35506e}
button:disabled{opacity:.4;cursor:default}
button.pri{background:#0e7490;border-color:#0e7490}
button.danger{color:#fca5a5}
.seg{display:flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.seg button{flex:1;border:none;border-radius:0;background:#080d16;color:var(--mute);padding:6px 10px}
.seg button.on{background:#0d2a38;color:var(--text)}
.iconbox{display:flex;gap:12px;align-items:center}
.iconprev{width:64px;height:64px;border-radius:10px;background:#080d16;border:1px dashed var(--line);display:flex;align-items:center;justify-content:center;overflow:hidden;flex:none}
.iconprev img{max-width:100%;max-height:100%}
.drop.over{outline:2px dashed var(--warn)}
.icons{display:grid;grid-template-columns:repeat(8,1fr);gap:6px;max-height:110px;overflow:auto;margin-top:6px}
.icons img{width:100%;aspect-ratio:1;object-fit:contain;background:#080d16;border-radius:6px;cursor:pointer;padding:3px;border:1px solid transparent}
.icons img:hover{border-color:var(--acc)}
input[type=color]{width:44px;height:32px;border:none;background:none;padding:0;flex:none}
.chk{display:flex;gap:6px;align-items:center;color:var(--mute);font-size:12.5px;margin-top:8px}
.recorder{cursor:pointer;text-align:center}
.recorder.rec{border-color:var(--warn);color:var(--warn)}
.empty{color:var(--mute)}
.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:#152033;border:1px solid var(--line);padding:8px 14px;border-radius:8px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.on{opacity:1}
@font-face{font-family:mdi;src:url(/mdi.ttf)}
.g{font-family:mdi;font-style:normal;line-height:1}
.glyphs{display:grid;grid-template-columns:repeat(8,1fr);gap:6px;max-height:150px;overflow:auto;margin-top:8px}
.glyphs span{font-family:mdi;font-size:24px;text-align:center;padding:6px 0;background:#080d16;border-radius:6px;cursor:pointer;border:1px solid transparent}
.glyphs span:hover{border-color:var(--acc)}
.iconprev .g{font-size:40px}
.results div{padding:6px 8px;border-radius:6px;cursor:pointer}
.results div:hover{background:#152033}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.chip{font-size:12px;padding:3px 9px;border-radius:999px;background:#080d16;border:1px solid var(--line);cursor:pointer}
.chip:hover{border-color:var(--acc)}
.chip.on{border-color:var(--acc);color:var(--acc)}
.chip .x{margin-left:6px;color:var(--mute)}
.switch{display:flex;align-items:center;gap:6px;color:var(--mute);font-size:12.5px;cursor:pointer}
</style></head><body>
<header>
  <h1>Ajazz Deck</h1>
  <span class="status"><span id="dot" class="dot"></span><span id="conn">…</span></span>
  <span class="status">On deck: <b id="ondeck">—</b></span>
  <span class="status">In front: <b id="front">—</b></span>
  <span class="spacer"></span>
  <label class="switch" style="margin:0"><input type="checkbox" id="auto"> Switch pages with the app in front</label>
  <div class="seg" id="theme"><button data-t="future">Future</button><button data-t="classic">Classic</button></div>
  <span class="status">Brightness</span><input id="bright" type="range" min="5" max="100" style="width:110px">
</header>
<main>
  <section>
    <div class="tabs" id="tabs"></div>
    <div class="deck">
      <div class="grid" id="grid"></div>
      <div class="side" id="side" title="Side screen"><img id="sideimg"></div>
    </div>
    <div class="hint">Click a key to edit it · drag one key onto another to swap · drop an image on a key to use it as the icon · double-click a tab to rename.</div>
  </section>
  <aside class="panel" id="editor"></aside>
</main>
<div class="toast" id="toast"></div>
<datalist id="applist"></datalist>
<script>
let S=null, page=0, deckPage=0, sel=null, apps=[], saveT=null, ver=0, META={recent:[]}, IS_WIN=false;
let GL={}, LV=0;
const $=id=>document.getElementById(id);
const api=(p,b)=>fetch(p,b?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}:{}).then(r=>r.json());
function toast(t){const e=$('toast');e.textContent=t;e.classList.add('on');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('on'),1700)}
function esc(s){return String(s??'').replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;')}
const keys=()=>{const p=S.pages[page];p.keys=p.keys||{};return p.keys};
const future=()=>S.theme!=='classic';
function field(lbl,html){return `<label>${lbl}</label>${html}`}

function applyMeta(r){
  META=r; deckPage=r.page;
  $('dot').className='dot'+(r.connected?' on':'');$('conn').textContent=r.connected?'Deck connected':'Deck not connected';
  $('ondeck').textContent=(S.pages[deckPage]||{}).name||'—';$('front').textContent=r.front||'—';
}
async function load(){
  const r=await api('/api/state');S=r.config;ver=r.version;page=r.page;IS_WIN=r.platform.startsWith('win');applyMeta(r);
  $('bright').value=S.brightness||70;$('auto').checked=S.auto_switch!==false;themeSeg();
  renderTabs();renderGrid();renderEditor();
}
function save(now){
  clearTimeout(saveT);
  saveT=setTimeout(async()=>{const r=await api('/api/config',{config:S});ver=r.version;saveT=null;renderGrid(true);renderTabs()},now?0:350);
}
function themeSeg(){[...$('theme').children].forEach(b=>{b.className=(b.dataset.t===(S.theme||'future'))?'on':'';b.onclick=()=>{S.theme=b.dataset.t;themeSeg();save(1);renderEditor()}})}
$('bright').oninput=e=>{S.brightness=+e.target.value;save()};
$('auto').onchange=e=>{S.auto_switch=e.target.checked;save(1)};

function renderTabs(){
  const t=$('tabs');t.innerHTML='';
  S.pages.forEach((p,i)=>{const b=document.createElement('div');b.className='tab'+(i==page?' on':'');
    b.innerHTML=(i==deckPage?'<span class="ondeck" title="Showing on the deck"></span>':'')+esc(p.name||('Page '+(i+1)))+((p.apps||[]).length?'<span class="auto" title="Shows automatically">AUTO</span>':'')+(i==0?'<span class="auto" style="color:var(--mute);border-color:var(--line)">HOME</span>':'');
    b.onclick=()=>{page=i;sel=null;api('/api/page',{page:i});deckPage=i;renderTabs();renderGrid();renderEditor()};
    b.ondblclick=()=>{const n=prompt('Page name',p.name);if(n){p.name=n;save(1);renderTabs()}};t.appendChild(b)});
  const a=document.createElement('div');a.className='tab';a.textContent='+ Page';
  a.onclick=()=>{S.pages.push({name:'Page '+(S.pages.length+1),apps:[],keys:{15:{glyph:'home',label:'Home',color:'#64748b',action:{type:'page',page:0}}}});page=S.pages.length-1;sel=null;save(1);api('/api/page',{page});renderTabs();renderGrid();renderEditor()};
  t.appendChild(a);
}
function renderGrid(bust){
  const g=$('grid');g.innerHTML='';const v=bust?Date.now():ver;
  for(let pos=1;pos<=15;pos++){
    const d=document.createElement('div');d.className='key'+(sel==pos?' sel':'');d.draggable=true;
    d.innerHTML=`<img src="/preview/key?page=${page}&pos=${pos}&v=${v}">`;
    d.onclick=()=>{sel=pos;renderGrid();renderEditor()};
    d.ondragstart=e=>e.dataTransfer.setData('text/key',pos);
    d.ondragover=e=>{e.preventDefault();d.classList.add('over')};
    d.ondragleave=()=>d.classList.remove('over');
    d.ondrop=e=>{e.preventDefault();d.classList.remove('over');
      if(e.dataTransfer.files.length){sel=pos;uploadIcon(e.dataTransfer.files[0]);return}
      const from=e.dataTransfer.getData('text/key');if(!from||from==pos)return;
      const k=keys(),a=k[from],b=k[pos];if(b)k[from]=b;else delete k[from];if(a)k[pos]=a;else delete k[pos];
      sel=pos;save(1);renderEditor()};
    g.appendChild(d);
  }
  $('sideimg').src='/preview/side?page='+page+'&v='+v;$('side').className='side'+(sel=='side'?' sel':'');
}
$('side').onclick=()=>{sel='side';renderGrid();renderEditor()};

/* ---------- page panel ---------- */
function pagePanel(ed){
  const p=S.pages[page];p.apps=p.apps||[];
  const recent=(META.recent||[]).filter(a=>!p.apps.includes(a));
  ed.innerHTML=`<h2>${esc(p.name)}</h2>
    ${field('Page name','<input type="text" id="pname" value="'+esc(p.name)+'">')}
    ${page==0?'<p class="hint">This is the home page. The deck returns here when you leave an app that has its own page.</p>':`
    <label>Show automatically when one of these apps is in front</label>
    <div class="chips" id="papps">${p.apps.map((a,i)=>`<span class="chip on" data-i="${i}">${esc(a)}<span class="x">×</span></span>`).join('')||'<span class="empty" style="font-size:12.5px">None. This page only shows when you pick it.</span>'}</div>
    <div class="row" style="margin-top:8px"><input type="text" id="addapp" placeholder="App name, e.g. Spotify"><button id="addbtn" style="flex:none">Add</button></div>
    ${recent.length?'<label>Recently used apps (click to add)</label><div class="chips" id="recent">'+recent.map(a=>`<span class="chip">${esc(a)}</span>`).join('')+'</div>':''}`}
    <p style="margin-top:16px"><button id="autoicon">Give every key on this page an icon</button></p>
    ${S.pages.length>1&&page>0?'<p><button class="danger" id="pdel">Delete this page</button></p>':''}
    <p class="hint">Tip: put a “Go to page” key on any page to jump between pages from the deck.</p>`;
  $('pname').oninput=e=>{p.name=e.target.value;renderTabs();save()};
  if(page>0){
    const add=n=>{n=n.trim();if(n&&!p.apps.includes(n)){p.apps.push(n);save(1);pagePanel(ed)}};
    $('addbtn').onclick=()=>add($('addapp').value);$('addapp').onkeydown=e=>{if(e.key=='Enter')add(e.target.value)};
    [...$('papps').querySelectorAll('.chip')].forEach(c=>c.onclick=()=>{p.apps.splice(+c.dataset.i,1);save(1);pagePanel(ed)});
    if($('recent'))[...$('recent').children].forEach(c=>c.onclick=()=>add(c.textContent));
  }
  $('autoicon').onclick=autoIcons;
  if($('pdel'))$('pdel').onclick=()=>{if(confirm('Delete page “'+p.name+'” and its keys?')){S.pages.splice(page,1);page=0;api('/api/page',{page:0});save(1);renderTabs();renderGrid();renderEditor()}};
}

/* ---------- key editor ---------- */
const LIVE_KINDS=[['nowplaying','Now playing'],['weather','Weather'],['cpu','CPU'],['mem','Memory'],['bat','Battery'],['clock','Clock']];
function renderEditor(){
  const ed=$('editor');
  if(sel=='side')return sideEditor(ed);
  if(!sel)return pagePanel(ed);
  const k=keys()[sel]||{};const isLive=!!k.live;
  const colorLbl=future()?'Accent color':'Background';
  let h=`<h2>Key ${sel}</h2><div class="seg" style="margin-bottom:8px"><button id="tBtn" class="${isLive?'':'on'}">Button</button><button id="tLive" class="${isLive?'on':''}">Live info</button></div>`;
  if(isLive){
    const L=k.live;
    h+=field('Shows','<select id="lkind">'+LIVE_KINDS.map(([v,t])=>`<option value="${v}" ${L.type==v?'selected':''}>${t}</option>`).join('')+'</select>');
    if(L.type=='weather')h+=cityFields(L);
    if(L.type=='nowplaying')h+='<p class="hint">Spotify or Apple Music. macOS will ask once to let Python see what’s playing.</p>';
    if(['cpu','mem','bat'].includes(L.type)&&!META.psutil)h+='<p class="hint" style="color:var(--warn)">Needs psutil: run <code>pip3 install psutil</code>, then restart the driver.</p>';
  }else{
    if(k.glyph&&!GL[k.glyph])loadGlyph(k.glyph).then(()=>{if(GL[k.glyph]&&sel)renderEditor()});
    const prev=k.icon?`<img src="/icons/${encodeURIComponent(k.icon)}">`:k.glyph?`<span class="g" style="color:${k.glyph_color||'#e2e8f0'}">${glyphChar(k.glyph)}</span>`:'<span class="empty">none</span>';
    h+=`<div class="iconbox drop" id="drop"><div class="iconprev">${prev}</div>
      <div><button id="up">Upload…</button> <button id="noicon" ${k.icon||k.glyph?'':'disabled'}>Remove</button>
      <div class="hint" style="margin-top:6px">or drop an image here</div></div></div>
      <input type="file" id="file" accept="image/*" hidden>
      ${field('Icon library','<input type="text" id="gq" placeholder="Search 7,000 icons: spotify, lock, rocket…">')}
      <div class="glyphs" id="glyphs"></div>
      ${k.glyph&&!k.icon?field('Icon color','<div class="row"><input type="color" id="gcolor" value="'+(k.glyph_color||'#e2e8f0')+'"><button id="gauto" style="flex:none">Match accent</button></div>'):''}
      <label>Your images</label><div class="icons" id="iconlib"></div>
      ${field('Label','<input type="text" id="label" value="'+esc(k.label)+'" placeholder="Text on the key">')}
      <div class="chk"><input type="checkbox" id="showlabel" ${k.show_label!==false?'checked':''}> show label with icon</div>`;
  }
  h+=field(colorLbl,'<div class="row"><input type="color" id="color" value="'+(k.color||(isLive?'#22d3ee':'#22d3ee'))+'"><span class="hint" style="margin:0">'+(future()?'Frame, glow and icon tint':'Key background')+'</span></div>');
  const a=k.action||{type:'none'};
  h+=field('When pressed','<select id="atype">'+[['none','Nothing'],['open','Open app, file or website'],['keys','Keyboard shortcut'],['text','Type text'],['shell','Run command'],['page','Go to page'],['editor','Open this editor']].map(([v,t])=>`<option value="${v}" ${a.type==v?'selected':''}>${t}</option>`).join('')+'</select>');
  h+=`<div id="afields"></div><div class="row" style="margin-top:16px"><button class="pri" id="test">Test action</button><button class="danger" id="clear">Clear key</button></div>`;
  ed.innerHTML=h;

  $('tBtn').onclick=()=>{const kk=set();delete kk.live;save(1);renderEditor()};
  $('tLive').onclick=()=>{const kk=set();if(!kk.live){kk.live={type:'nowplaying'};kk.color=kk.color||'#34d399'}save(1);renderEditor()};
  $('color').oninput=e=>{set().color=e.target.value;save()};
  $('atype').onchange=e=>{set().action={type:e.target.value};save(1);actionFields()};
  $('test').onclick=()=>{api('/api/test',{action:(keys()[sel]||{}).action});toast('Action sent')};
  $('clear').onclick=()=>{delete keys()[sel];save(1);renderEditor()};
  if(isLive){
    $('lkind').onchange=e=>{const kk=set();kk.live={type:e.target.value,units:'f'};
      if(e.target.value=='nowplaying'&&(!kk.action||kk.action.type=='none'))kk.action={type:'keys',combo:'play'};save(1);renderEditor()};
    if(k.live.type=='weather')wireCity(k.live,()=>{const kk=set();if(!kk.action||kk.action.type=='none'||/google\.com\/search/.test(kk.action.target||''))kk.action={type:'open',target:'https://www.google.com/search?q=weather+'+encodeURIComponent(kk.live.name||'')}});
  }else{
    $('up').onclick=()=>$('file').click();
    $('file').onchange=e=>e.target.files[0]&&uploadIcon(e.target.files[0]);
    const dz=$('drop');dz.ondragover=e=>{e.preventDefault();dz.classList.add('over')};dz.ondragleave=()=>dz.classList.remove('over');
    dz.ondrop=e=>{e.preventDefault();dz.classList.remove('over');e.dataTransfer.files[0]&&uploadIcon(e.dataTransfer.files[0])};
    $('noicon').onclick=()=>{const kk=set();delete kk.icon;delete kk.glyph;save(1);renderEditor()};
    $('label').oninput=e=>{set().label=e.target.value;save()};
    $('showlabel').onchange=e=>{set().show_label=e.target.checked;save(1)};
    let gt=null;$('gq').oninput=e=>{clearTimeout(gt);gt=setTimeout(()=>glyphSearch(e.target.value),200)};
    if($('gcolor')){$('gcolor').oninput=e=>{set().glyph_color=e.target.value;save()};$('gauto').onclick=()=>{delete set().glyph_color;save(1);renderEditor()}}
    iconLibrary();
  }
  actionFields();
}
function set(){const k=keys();k[sel]=k[sel]||{color:'#22d3ee'};return k[sel]}
function glyphChar(n){const c=GL[n];return c?String.fromCodePoint(c):''}
async function loadGlyph(n){const r=await api('/api/glyphs?q='+encodeURIComponent(n));r.forEach(([a,c])=>GL[a]=c)}
async function glyphSearch(q){
  const box=$('glyphs');if(!box)return;if(!q.trim()){box.innerHTML='';return}
  const r=await api('/api/glyphs?q='+encodeURIComponent(q));
  if(!r.length){box.innerHTML='<span style="grid-column:1/-1;font:12px sans-serif;color:var(--mute)">No match (or the icon library is still downloading)</span>';return}
  r.forEach(([n,c])=>GL[n]=c);
  box.innerHTML=r.map(([n,c])=>`<span title="${n}">${String.fromCodePoint(c)}</span>`).join('');
  [...box.children].forEach((sp,i)=>sp.onclick=()=>{const kk=set();kk.glyph=r[i][0];delete kk.icon;save(1);renderEditor()});
}
async function iconLibrary(){
  const icons=await api('/api/icons');const L=$('iconlib');if(!L)return;
  L.innerHTML=icons.map(f=>`<img title="${esc(f)}" src="/icons/${encodeURIComponent(f)}">`).join('')||'<span class="empty" style="grid-column:1/-1;font-size:12px">Uploaded images and app icons appear here.</span>';
  [...L.querySelectorAll('img')].forEach((im,i)=>im.onclick=()=>{const kk=set();kk.icon=icons[i];delete kk.glyph;save(1);renderEditor()});
}
function uploadIcon(file){
  const r=new FileReader();r.onload=async()=>{const res=await api('/api/icon',{name:file.name,data:r.result});
    if(res.file){const kk=set();kk.icon=res.file;delete kk.glyph;delete kk.live;save(1);renderEditor();toast('Icon added')}else toast(res.error||'Upload failed')};r.readAsDataURL(file);
}
function cityFields(L){
  return field('City','<div class="row"><input type="text" id="city" value="'+esc(L.name)+'" placeholder="e.g. Chicago"><button id="find" style="flex:none">Find</button></div><div class="results" id="cres"></div>')+
    field('Units','<div class="seg"><button id="uF" class="'+(L.units!='c'?'on':'')+'">°F</button><button id="uC" class="'+(L.units=='c'?'on':'')+'">°C</button></div>')+
    '<p class="hint">Updates every 10 minutes from Open-Meteo (free, no account).</p>';
}
function wireCity(L,onPick){
  const go=async()=>{const q=$('city').value.trim();if(!q)return;$('cres').innerHTML='<div class="empty">Searching…</div>';
    const r=await api('/api/geocode?q='+encodeURIComponent(q));
    if(!Array.isArray(r)||!r.length){$('cres').innerHTML='<div class="empty">'+(r&&r.error?'Lookup failed: '+esc(r.error):'No places found')+'</div>';return}
    $('cres').innerHTML=r.map(x=>`<div>${esc(x.name)}</div>`).join('');
    [...$('cres').children].forEach((d,i)=>d.onclick=()=>{L.name=r[i].name;L.lat=r[i].lat;L.lon=r[i].lon;onPick&&onPick();save(1);renderEditor();toast('Weather for '+r[i].name)})};
  $('find').onclick=go;$('city').onkeydown=e=>{if(e.key=='Enter')go()};
  $('uF').onclick=()=>{L.units='f';save(1);renderEditor()};$('uC').onclick=()=>{L.units='c';save(1);renderEditor()};
}
function actionFields(){
  const k=keys()[sel]||{},a=k.action||{},F=$('afields');if(!F)return;
  if(a.type=='open'){
    F.innerHTML=field('App, file or website','<input type="text" id="target" list="applist" value="'+esc(a.target)+'" placeholder="Start typing an app name, or paste a URL">')+
      (k.live?'':'<div class="row" style="margin-top:8px"><button id="appicon">Use the app’s icon</button></div>');
    $('target').oninput=e=>{let v=e.target.value;const m=apps.find(x=>x.name.toLowerCase()==v.toLowerCase());
      if(m){v=m.path;e.target.value=v;const kk=set();if(!kk.live){if(!kk.label)kk.label=m.name;if(!kk.icon&&!kk.glyph)fetchAppIcon(m.path,true)}}
      set().action={type:'open',target:v};save()};
    if($('appicon'))$('appicon').onclick=()=>fetchAppIcon($('target').value,false);
  }else if(a.type=='keys'){
    F.innerHTML=field('Shortcut','<input type="text" id="combo" class="recorder" readonly value="'+esc(a.combo)+'" placeholder="Click, then press the keys">')+
      field('…or a media key','<select id="media"><option value="">—</option>'+[['play','Play / pause'],['next','Next track'],['prev','Previous track'],['volup','Volume up'],['voldown','Volume down'],['mute','Mute']].map(([v,t])=>`<option value="${v}" ${a.combo==v?'selected':''}>${t}</option>`).join('')+'</select>')+
      '<div class="hint">macOS: Python needs Accessibility permission for shortcuts and typing.</div>';
    const c=$('combo');
    c.onclick=()=>{c.classList.add('rec');c.value='Press keys…'};
    c.onblur=()=>{c.classList.remove('rec');if(c.value=='Press keys…')c.value=(set().action||{}).combo||''};
    c.onkeydown=e=>{if(!c.classList.contains('rec'))return;e.preventDefault();
      const mods=[];if(e.metaKey)mods.push(IS_WIN?'win':'cmd');if(e.ctrlKey)mods.push('ctrl');if(e.altKey)mods.push('alt');if(e.shiftKey)mods.push('shift');
      if(['Meta','Control','Alt','Shift'].includes(e.key)){c.value=mods.join('+')+'+…';return}
      const map={ArrowUp:'up',ArrowDown:'down',ArrowLeft:'left',ArrowRight:'right',' ':'space',Escape:'esc',Enter:'enter',Backspace:'backspace',Delete:'delete',Tab:'tab',PageUp:'pageup',PageDown:'pagedown',Home:'home',End:'end'};
      const code={BracketLeft:'[',BracketRight:']',Minus:'-',Equal:'=',Slash:'/',Backquote:'`',Comma:',',Period:'.',Semicolon:';',Quote:"'",Backslash:'\\'};
      let key=map[e.key]||(/^F\d+$/.test(e.key)?e.key.toLowerCase():code[e.code]||(e.code.startsWith('Key')?e.code.slice(3).toLowerCase():e.code.startsWith('Digit')?e.code.slice(5):e.key.toLowerCase()));
      const combo=[...mods,key].join('+');c.value=combo;c.classList.remove('rec');set().action={type:'keys',combo};save(1)};
    $('media').onchange=e=>{if(e.target.value){set().action={type:'keys',combo:e.target.value};c.value=e.target.value;save(1)}};
  }else if(a.type=='text'){
    F.innerHTML=field('Text to type','<textarea id="txt">'+esc(a.text)+'</textarea>');
    $('txt').oninput=e=>{set().action={type:'text',text:e.target.value};save()};
  }else if(a.type=='shell'){
    F.innerHTML=field('Command','<textarea id="cmd" placeholder="e.g. say hello">'+esc(a.command)+'</textarea>');
    $('cmd').oninput=e=>{set().action={type:'shell',command:e.target.value};save()};
  }else if(a.type=='page'){
    F.innerHTML=field('Page','<select id="pg">'+S.pages.map((p,i)=>`<option value="${i}" ${a.page==i?'selected':''}>${esc(p.name)}</option>`).join('')+`<option value="next" ${a.page=='next'?'selected':''}>Next page</option><option value="prev" ${a.page=='prev'?'selected':''}>Previous page</option></select>`);
    const pg=$('pg');const setp=()=>{const v=pg.value;set().action={type:'page',page:isNaN(+v)?v:+v};save(1)};pg.onchange=setp;if(a.page===undefined)setp();
  }else F.innerHTML='';
}
async function fetchAppIcon(path,quiet){
  if(!path)return;const r=await api('/api/appicon',{path});
  if(r.file){const kk=set();kk.icon=r.file;delete kk.glyph;save(1);renderEditor();if(!quiet)toast('App icon added')}else if(!quiet)toast('Couldn’t get an icon for that');
}
const AUTO={'cmd+c':'content-copy','ctrl+c':'content-copy','cmd+v':'content-paste','ctrl+v':'content-paste','cmd+x':'content-cut','cmd+z':'undo','cmd+s':'content-save',
  'cmd+shift+4':'camera','cmd+shift+3':'monitor-screenshot','cmd+shift+5':'record-rec','ctrl+cmd+q':'lock','win+l':'lock',
  volup:'volume-plus',voldown:'volume-minus',mute:'volume-off',play:'play-pause',next:'skip-next',prev:'skip-previous'};
const SITES=[['github','github'],['youtube','youtube'],['mail.google','gmail'],['gmail','gmail'],['calendar','calendar'],['spotify','spotify'],['reddit','reddit'],['netflix','netflix'],['twitch','twitch'],['slack','slack'],['discord','discord'],['amazon','shopping'],['maps','map-marker'],['claude','robot-happy-outline']];
async function autoIcons(){
  const K=keys();let n=0;toast('Adding icons…');
  for(const pos of Object.keys(K)){const k=K[pos],a=k.action||{};if(k.icon||k.glyph||k.live)continue;
    if(a.type=='open'&&a.target){
      if(/^[a-z]+:\/\//i.test(a.target)){const m=SITES.find(([s])=>a.target.includes(s));k.glyph=m?m[1]:'web';n++}
      else{const r=await api('/api/appicon',{path:a.target});if(r.file){k.icon=r.file}else{k.glyph='application-outline'}n++}}
    else if(a.type=='keys'){k.glyph=AUTO[(a.combo||'').toLowerCase()]||'keyboard-outline';n++}
    else if(a.type=='text'){k.glyph='form-textbox';n++}
    else if(a.type=='shell'){k.glyph='console';n++}
    else if(a.type=='page'){k.glyph=a.page=='prev'?'arrow-left-bold':a.page===0?'home':'arrow-right-bold';n++}
    else if(a.type=='editor'){k.glyph='pencil';n++}}
  save(1);renderEditor();toast(n?`Added ${n} icon${n>1?'s':''}`:'Every key already has an icon');
}

/* ---------- side strip ---------- */
function sideEditor(ed){
  const s=S.side=S.side||{type:'auto',height:360};
  const types=[['auto','Smart: music when playing, otherwise system status'],['weather','Clock + weather'],['clock','Clock'],['text','Text'],['image','Image'],['none','Nothing']];
  let h=`<h2>Side screen</h2>${field('Shows','<select id="stype">'+types.map(([v,t])=>`<option value="${v}" ${s.type==v?'selected':''}>${t}</option>`).join('')+'</select>')}`;
  if(s.type=='auto'||s.type=='weather'){s.live=s.live||{type:'weather',units:'f'};h+=(s.type=='auto'?'<p class="hint">Weather is optional here; leave the city empty to skip it.</p>':'')+cityFields(s.live)}
  if(s.type=='text')h+=field('Text (new line = Enter)','<textarea id="stext">'+esc(s.text)+'</textarea>');
  if(s.type=='image')h+=field('Image (stretched to 80 × height)','<button id="simg">Upload image…</button> <span class="hint">'+esc(s.image||'')+'</span><input type="file" id="sfile" accept="image/*" hidden>');
  h+=field('Background','<input type="color" id="scolor" value="'+(s.color||'#05080f')+'">')+field('Height (px, max ~370)','<input type="text" id="sh" value="'+(s.height||360)+'">');
  ed.innerHTML=h;
  if(s.type=='auto'||s.type=='weather')wireCity(s.live,null);
  if($('stext'))$('stext').oninput=e=>{s.text=e.target.value;save()};
  if($('simg')){$('simg').onclick=()=>$('sfile').click();
    $('sfile').onchange=e=>{const f=e.target.files[0];if(!f)return;const r=new FileReader();r.onload=async()=>{const res=await api('/api/icon',{name:'side_'+f.name,data:r.result});if(res.file){s.image=res.file;save(1);sideEditor(ed)}};r.readAsDataURL(f)}}
  $('stype').onchange=e=>{s.type=e.target.value;save(1);sideEditor(ed)};
  $('scolor').oninput=e=>{s.color=e.target.value;save()};
  $('sh').onchange=e=>{const v=Math.max(80,Math.min(372,parseInt(e.target.value)||360));s.height=v;e.target.value=v;save(1)};
}

(async()=>{await load();
  apps=await api('/api/apps');$('applist').innerHTML=apps.map(a=>`<option value="${esc(a.name)}">`).join('');
  setInterval(async()=>{const r=await api('/api/state');const oldDeck=deckPage;applyMeta(r);
    if(saveT===null&&r.version>ver){S=r.config;ver=r.version;renderGrid();if(sel&&sel!='side'&&!document.activeElement.matches('input,textarea'))renderEditor()}
    else if(r.live_version!==LV){const t=Date.now();document.querySelectorAll('#grid img,#sideimg').forEach(im=>{im.src=im.src.replace(/v=\d+/,'v='+t)})}
    LV=r.live_version;
    if(oldDeck!==deckPage)renderTabs();
  },1500);
})();
</script></body></html>
"""


# ---------------------------------------------------------------- main
def main():
    here = os.path.dirname(os.path.abspath(__file__))
    legacy = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".json") else \
        os.path.join(here, "deck_config.json")
    state = State(load_config(legacy))
    print(f"Settings folder: {DATA_DIR}")
    try:
        start_server(state)
    except OSError as e:
        sys.exit(f"Port {PORT} is busy - is the driver already running? ({e})")
    threading.Thread(target=mdi_names, daemon=True).start()
    threading.Thread(target=live_loop, args=(state,), daemon=True).start()
    if "--open" in sys.argv:
        webbrowser.open(f"http://localhost:{PORT}")
    try:
        device_loop(state)
    except KeyboardInterrupt:
        print("Bye.")


if __name__ == "__main__":
    main()
