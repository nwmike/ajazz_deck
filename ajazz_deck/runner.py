"""The device loop: paint the deck, handle key presses, reconnect, watch config.json."""
import json
import os
import threading
import time

from PIL import Image
from .actions import run_action
from .common import CONFIG_PATH
from .config import migrate
from .device import Deck, SIDE_INDEX, pos_to_hw
from .render import accent_of, render_key, render_side
from .state import snapshot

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
