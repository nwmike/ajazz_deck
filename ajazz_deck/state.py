"""Shared State (config, current page, repaint flags) and snapshot() for rendering."""
import copy
import re
import threading
import time

from .common import debug
from .config import migrate, save_config
from .live import LIVE, LIVE_LOCK

SETTLE = 2.0   # seconds an app change can't override a page just picked on the deck


def return_after(cfg):
    """Idle seconds before a picked page gives way to the front app's page (0 = never)."""
    try:
        return max(0.0, float(cfg.get("return_after", 15)))
    except (TypeError, ValueError):
        return 15.0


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
        self.stopped = False      # ends device_loop (tests)
        self.front = ""           # front_app()'s "Name|bundle.id"
        self.hold = None          # page picked by hand: "key", "editor" or None (automatic)
        self.picked = self.touched = 0.0

    def set_config(self, cfg):
        with self.lock:
            self.cfg = migrate(cfg)
            self.page = min(self.page, len(self.cfg["pages"]) - 1)
            save_config(self.cfg)
            self.dirty = True
            self.version += 1

    def _show(self, page):
        """Switch to page (an index). Call with the lock held."""
        page = max(0, min(page, len(self.cfg["pages"]) - 1))
        if page != self.page:
            self.page = page
            self.dirty = True
            self.version += 1

    def go_page(self, page, hold="key"):
        """Show a page the user picked. hold="key": picked on the deck, so it goes back to
        the front app's page once the deck is left alone (see tick). hold="editor": picked
        in the editor, stays until another app comes to the front."""
        with self.lock:
            if page == "next":
                page = (self.page + 1) % len(self.cfg["pages"])
            elif page == "prev":
                page = (self.page - 1) % len(self.cfg["pages"])
            self._show(int(page))
            self.hold = hold
            self.picked = self.touched = time.monotonic()

    def touch(self):
        """A key was pressed or released: restart the idle countdown."""
        self.touched = time.monotonic()

    def _show_front(self):
        """Show the front app's page. Call with the lock held."""
        self.hold = None
        target = self.page_for_app(self.front)
        if target is None and self.cfg["pages"][self.page].get("apps"):
            target = 0   # leaving an app's page for an app without one
        if target is not None:
            debug(f"  -> page {self.cfg['pages'][target].get('name')}")
            self._show(target)

    def tick(self):
        """Called regularly: end a page picked on the deck once it has been idle long enough."""
        with self.lock:
            after = return_after(self.cfg)
            if (self.hold == "key" and after and self.front and self.cfg.get("auto_switch", True)
                    and time.monotonic() - self.touched >= after):
                debug("Deck idle, back to the front app's page")
                self._show_front()

    def opening(self, target):
        """An "open" key was pressed. If that app is already in front, no app change will
        follow, so show its page now. Otherwise let the coming change through."""
        name = re.split(r"[\\/]", str(target).rstrip("\\/"))[-1]
        name = re.sub(r"\.(app|exe)$", "", name, flags=re.I).lower()
        with self.lock:
            self.hold = None if self.hold == "key" else self.hold
            if name and name in self.front.lower().split("|") and self.cfg.get("auto_switch", True) \
                    and self.page_for_app(self.front) is not None:
                self._show_front()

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
            self.front = app
            if not self.cfg.get("auto_switch", True):
                return
            if self.hold == "key" and time.monotonic() - self.picked < SETTLE:
                debug("  (ignored: a page was just picked on the deck)")
                return   # tick() catches up once the deck is idle
            self._show_front()

    def keys(self, page=None):
        p = self.page if page is None else page
        return self.cfg["pages"][p].get("keys", {})



def snapshot(state):
    with state.lock:
        cfg = copy.deepcopy(state.cfg)
        page = state.page
    return cfg, page, cfg.get("theme", "future")
