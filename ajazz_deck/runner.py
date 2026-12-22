"""The device loop: paint the deck, handle key presses, reconnect, watch config.json."""
import json
import os
import threading
import time
from collections import deque

from PIL import Image
from .actions import run_action
from .common import CONFIG_PATH, debug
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
    return page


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


BOUNCE = 0.4         # seconds a repeat press still counts for the page it just left
ASLEEP = 20          # a gap this long between loops means the computer slept
RECONNECT_EVERY = 3  # seconds between attempts to open the deck


def key_at(cfg, page, pos):
    pages = cfg["pages"]
    return (pages[page].get("keys") or {}).get(str(pos)) if page < len(pages) else None


def device_loop(state):
    last_wait = None
    while not state.stopped:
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
            shown = None         # page on the deck's screen (state.page may be ahead of it)
            queue = deque()      # (pos, down, page the user was looking at)
            last_pos = None      # last key pressed
            switched = None      # (page left, key that was pressed, when the new page was up)

            def repaint():
                nonlocal shown, switched
                t0, old = time.monotonic(), shown
                shown = paint(deck, state)
                if old is not None and old != shown:
                    # Presses made while drawing were aimed at the page that was there.
                    queue.extend((p, d, old) for p, d in deck.read_pending())
                    switched = (old, last_pos, time.monotonic())
                    debug(f"Page {old} -> {shown} drawn in {switched[2] - t0:.2f} s, {len(queue)} events waiting")

            last_loop = time.time()
            while not state.stopped:
                if time.time() - last_loop > ASLEEP:
                    print("Back from sleep, repainting the deck.")
                    deck.wake()
                    state.dirty = True
                last_loop = time.time()
                if state.dirty:
                    repaint()
                elif state.live_dirty:
                    paint_live(deck, state)
                ev = queue.popleft() if queue else deck.read_key(100)
                if ev:
                    pos, down = ev[:2]
                    state.touch()
                    cfg, _, theme = snapshot(state)
                    page = ev[2] if len(ev) > 2 else shown
                    if down and switched and len(ev) == 2 and pos == switched[1] \
                            and time.monotonic() - switched[2] < BOUNCE:
                        page = switched[0]   # double press: Home twice is Home, not Home + key 15
                    k = key_at(cfg, page, pos)
                    if down:
                        debug(f"Key {pos} on page {page}: {(k or {}).get('label') or '-'}")
                        last_pos = pos
                    if k and down:
                        if page == shown:
                            flash(deck, pos, k, theme)
                        pressed[pos] = (k, theme)
                        action = k.get("action") or {}
                        if action.get("type") == "page":   # instant, and keeps presses in order
                            run_action(action, state)
                        else:
                            threading.Thread(target=run_action, args=(action, state), daemon=True).start()
                    elif not down and pos in pressed:
                        # Restore the key from the page showing NOW. If the press
                        # switched pages, that's the new page's key, not the one
                        # that was pressed (this was the "wrong key after switching" bug).
                        pressed.pop(pos)
                        time.sleep(0.03)
                        if state.dirty:
                            repaint()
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
