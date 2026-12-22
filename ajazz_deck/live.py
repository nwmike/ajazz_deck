"""Live data: front app, now playing, system stats, weather, and the live_loop thread."""
import copy
import json
import glob
import os
import plistlib
import re
import subprocess
import threading
import time
from urllib.parse import quote, urlparse

from .common import psutil
from .common import IS_MAC, IS_WIN, http_get

LIVE = {"cpu": None, "mem": None, "bat": None, "charging": False,
        "np": None, "front": "", "recent": [], "finder": None, "xcode": None,
        "xcode_pending": None, "browser": None, "sim": None}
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



# -- Finder (macOS): the folder in the front window, while Finder is the front app.
# Asking Finder (not os.listdir) means Python never needs Desktop/Documents access.
_FINDER_SCRIPT = """tell application "Finder"
set sel to 0
try
set sel to count of (get selection)
end try
if (count of Finder windows) is 0 then
set t to desktop
else
set t to target of front Finder window
end if
set n to ""
try
set n to count of items of t
end try
try
return (POSIX path of (t as alias)) & "|" & sel & "|" & n
on error
return "|" & sel & "|" & n
end try
end tell"""


def is_finder(app: str) -> bool:
    """app is front_app()'s 'Name|bundle.id' string."""
    return "com.apple.finder" in app.lower().split("|") or app.split("|")[0] == "Finder"


def finder_info():
    """{'path', 'name', 'items', 'selected'} for Finder's front window, or None.
    path is '' for windows that aren't a folder (Recents, AirDrop, search results)."""
    if not IS_MAC:
        return None
    try:
        out = subprocess.run(["osascript", "-e", _FINDER_SCRIPT], capture_output=True, text=True,
                             timeout=3).stdout.strip()
    except Exception:
        return None
    parts = out.rsplit("|", 2)   # the path itself may contain "|"
    if len(parts) != 3:
        return None
    path, sel, n = parts
    num = lambda x: int(x) if x.strip().isdigit() else None
    name = os.path.basename(path.rstrip("/")) or ("/" if path else "Finder")
    return {"path": path, "name": name, "items": num(n), "selected": num(sel) or 0}


# -- Xcode (macOS): project, scheme, build status, while Xcode is the front app.
# Two sources, because Xcode only reports progress for actions started by AppleScript:
#  * AppleScript: the open project, its scheme, and whether a scheme action that the
#    deck started (action type "xcode") is still running.
#  * DerivedData build/test logs: the result of every build, including ⌘B in Xcode.
#    Written when a build finishes, so they can't show a build in progress.
_XCODE_SCRIPT = """tell application "Xcode"
if (count of workspace documents) is 0 then return "none"
set ws to active workspace document
if ws is missing value then return "none"
set wsPath to path of ws
set schemeText to ""
try
set schemeText to name of active scheme of ws
end try
set resultText to ""
try
set r to last scheme action result of ws
if r is not missing value then set resultText to (status of r as string) & "~" & (completed of r)
end try
return wsPath & "|" & schemeText & "|" & resultText
end tell"""
DERIVED_DATA = os.path.expanduser("~/Library/Developer/Xcode/DerivedData")
MAC_EPOCH = 978307200          # Xcode log times count from 2001-01-01
_dd = {"map": {}, "scanned": 0}  # project path -> DerivedData folder
_manifests = {}                  # manifest path -> ((mtime, size), newest entry)


def is_xcode(app: str) -> bool:
    return "com.apple.dt.xcode" in app.lower().split("|") or app.split("|")[0] == "Xcode"


def _derived_dir(ws_path):
    """The DerivedData folder whose info.plist names this project (rescans at most every 30 s)."""
    if ws_path in _dd["map"] or time.time() - _dd["scanned"] < 30:
        return _dd["map"].get(ws_path)
    _dd["scanned"] = time.time()
    for info in glob.glob(os.path.join(DERIVED_DATA, "*", "info.plist")):
        try:
            with open(info, "rb") as f:
                wp = plistlib.load(f).get("WorkspacePath")
        except Exception:
            continue
        if wp:
            _dd["map"][wp.rstrip("/")] = os.path.dirname(info)
    return _dd["map"].get(ws_path)


def _newest_log(manifest):
    """Newest finished entry of one LogStoreManifest.plist, cached until the file changes."""
    try:
        st = os.stat(manifest)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    cached = _manifests.get(manifest)
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        with open(manifest, "rb") as f:
            logs = list((plistlib.load(f).get("logs") or {}).values())
    except Exception:
        return None
    logs = [v for v in logs if v.get("timeStoppedRecording")]
    if not logs:
        entry = None
    else:
        v = max(logs, key=lambda v: v["timeStoppedRecording"])
        po = v.get("primaryObservable") or {}
        entry = {"title": v.get("title", ""),
                 "status": po.get("highLevelStatus", ""),        # S ok, W warnings, E errors
                 "errors": int(po.get("totalNumberOfErrors") or 0),
                 "warnings": int(po.get("totalNumberOfWarnings") or 0),
                 "test_failures": int(po.get("totalNumberOfTestFailures") or 0),
                 "started": v.get("timeStartedRecording", 0) + MAC_EPOCH,
                 "finished": v["timeStoppedRecording"] + MAC_EPOCH}
    _manifests[manifest] = (stamp, entry)
    return entry


def xcode_last_result(ws_path):
    """Newest build or test result for this project, from Xcode's own logs."""
    folder = _derived_dir(ws_path)
    if not folder:
        return None
    found = [e for e in (_newest_log(os.path.join(folder, "Logs", kind, "LogStoreManifest.plist"))
                         for kind in ("Build", "Test")) if e]
    return max(found, key=lambda e: e["finished"]) if found else None


def xcode_info():
    """{'project', 'path', 'scheme', 'running', 'action', 'last'} for Xcode's front project.
    project is None when no project is open; None overall if Xcode can't be asked."""
    if not IS_MAC:
        return None
    try:
        out = subprocess.run(["osascript", "-e", _XCODE_SCRIPT], capture_output=True, text=True,
                             timeout=3).stdout.strip()
    except Exception:
        return None
    if out == "none":
        return {"project": None, "path": "", "scheme": "", "running": False, "action": None, "last": None}
    parts = out.rsplit("|", 2)    # the path may contain "|"
    if len(parts) != 3:
        return None
    path, scheme, result = parts
    path = path.rstrip("/")
    status, _, completed = result.partition("~")
    running = completed == "false" and status in ("running", "not yet started")
    with LIVE_LOCK:
        pending = LIVE["xcode_pending"]
    action = pending["do"] if running and pending else None
    return {"project": os.path.splitext(os.path.basename(path))[0], "path": path, "scheme": scheme,
            "running": running, "action": action, "last": xcode_last_result(path)}


# -- Browsers (macOS): the front tab's title and site, while a browser is the front app.
# Chromium browsers share Chrome's AppleScript dictionary. Firefox has none: name only.
_SAFARI_SCRIPT = """tell application "Safari"
if (count of windows) is 0 then return "nowindow"
set t to current tab of front window
return "normal" & linefeed & (URL of t) & linefeed & (name of t)
end tell"""
_CHROMIUM_SCRIPT = """tell application "{app}"
if (count of windows) is 0 then return "nowindow"
set w to front window
set m to "normal"
try
set m to mode of w
end try
set t to active tab of w
return m & linefeed & (URL of t) & linefeed & (title of t)
end tell"""
CHROMIUM = ("Google Chrome", "Arc", "Brave Browser", "Microsoft Edge", "Chromium", "Vivaldi")
BROWSERS = ("Safari", "Firefox") + CHROMIUM


def browser_of(app: str):
    """Browser name if front_app()'s 'Name|bundle.id' is a browser we know, else None."""
    name = app.split("|")[0]
    return name if name in BROWSERS else None


def site_of(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def browser_info(name):
    """{'browser', 'url', 'title', 'site', 'private'} for the front tab, or None if the browser
    can't be asked. url/title are '' with no window, for Firefox, and for private windows."""
    if not IS_MAC or name not in BROWSERS:
        return None
    blank = {"browser": name, "url": "", "title": "", "site": "", "private": False}
    if name == "Firefox":
        return blank
    script = _SAFARI_SCRIPT if name == "Safari" else _CHROMIUM_SCRIPT.replace("{app}", name)
    try:
        out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True,
                             timeout=3).stdout.rstrip("\n")
    except Exception:
        return None
    if out == "nowindow":
        return blank
    parts = out.split("\n", 2)
    if len(parts) != 3:
        return None
    mode, url, title = parts
    if mode == "incognito":
        return dict(blank, private=True)
    return dict(blank, url=url, title=title.strip(), site=site_of(url))


def front_loop(state):
    """Front app every 0.5 s, on its own thread: live_loop can block for seconds (AppleScript
    to an app that is still launching, slow weather), which used to delay page switches."""
    while True:
        app = front_app()
        if app and app != state.front:
            state.on_front_app(app)
        state.tick()
        time.sleep(0.5)


def live_loop(state):
    """Front app's own data every 1 s, system stats every 3 s, now playing every 2 s, weather every 10 min."""
    t_sys, t_np, t_wx = 0, 0, 0
    if psutil:
        psutil.cpu_percent(None)
    while True:
        now = time.time()
        changed = False
        last_front = state.front
        fi = finder_info() if last_front and is_finder(last_front) else None
        xc = xcode_info() if last_front and is_xcode(last_front) else None
        br = browser_info(browser_of(last_front)) if last_front and browser_of(last_front) else None
        with LIVE_LOCK:
            if fi != LIVE["finder"]:
                LIVE["finder"] = fi
                changed = True
            if xc != LIVE["xcode"]:
                LIVE["xcode"] = xc
                changed = True
            if br != LIVE["browser"]:
                LIVE["browser"] = br
                changed = True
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
