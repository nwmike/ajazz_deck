"""What a key press does: open, keys, text, shell, page, editor."""
import os
import re
import subprocess
import time
import webbrowser

from .common import IS_MAC, IS_WIN, PORT
from .live import LIVE, LIVE_LOCK, _running, live_get
from .sim import send as sim_send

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


XCODE_ACTIONS = ("build", "run", "test", "clean", "stop")


def run_action(action: dict, state=None):
    if not action:
        return
    kind = action.get("type")
    try:
        if kind == "open":
            target = action.get("target", "")
            if state:
                state.opening(target)
            if re.match(r"^[a-z][a-z0-9+.-]*://", target):
                webbrowser.open(target)
            elif IS_MAC:
                subprocess.Popen(["open", target])
            elif IS_WIN:
                os.startfile(target)
            else:
                subprocess.Popen(["xdg-open", target])
        elif kind == "shell":
            # While that app is in front: $AJAZZ_FINDER_DIR (Finder's folder),
            # $AJAZZ_BROWSER_URL / $AJAZZ_BROWSER_TITLE (the browser's front tab). Else empty.
            br = live_get("browser") or {}
            env = dict(os.environ, AJAZZ_FINDER_DIR=(live_get("finder") or {}).get("path", ""),
                       AJAZZ_BROWSER_URL=br.get("url", ""), AJAZZ_BROWSER_TITLE=br.get("title", ""))
            subprocess.Popen(action.get("command", ""), shell=True, env=env)
        elif kind == "keys":
            kb, keys = _keyboard(), _parse_combo(action.get("combo", ""))
            for k in keys:
                kb.press(k)
            for k in reversed(keys):
                kb.release(k)
        elif kind == "text":
            _keyboard().type(action.get("text", ""))
        elif kind == "page" and state:
            state.go_page(action.get("page", 0))
        elif kind == "xcode":
            # Through AppleScript (not ⌘B) so Xcode reports progress; see live.xcode_info().
            do = action.get("do", "build")
            if do in XCODE_ACTIONS and IS_MAC and _running("Xcode"):
                with LIVE_LOCK:
                    LIVE["xcode_pending"] = {"do": do, "t": time.time()}
                subprocess.run(["osascript", "-e", f'tell application "Xcode" to {do} active workspace document'],
                               capture_output=True, timeout=10)
        elif kind == "sim":
            sim_send(action.get("do"))
        elif kind == "editor":
            webbrowser.open(f"http://localhost:{PORT}")
    except Exception as e:
        print(f"  action failed: {e}")
