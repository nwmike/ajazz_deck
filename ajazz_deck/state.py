"""Shared State (config, current page, repaint flags) and snapshot() for rendering."""
import copy
import threading

from .common import debug
from .config import migrate, save_config
from .live import LIVE, LIVE_LOCK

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



def snapshot(state):
    with state.lock:
        cfg = copy.deepcopy(state.cfg)
        page = state.page
    return cfg, page, cfg.get("theme", "future")
