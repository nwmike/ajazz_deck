"""The localhost-only web editor: page, JSON API, server-rendered previews."""
import base64
import copy
import io
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

from .common import psutil
from PIL import Image
from .actions import run_action
from .apps import app_icon, list_apps, safe_name
from .common import ICON_DIR, PORT, icon_path
from .live import LIVE, LIVE_LOCK, geocode
from .render import MDI_TTF, mdi_names, render_key, render_side
from .sim import EVENTS, NUMBERS, SWITCHES
from .state import State

EDITOR_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editor.html")


def editor_html() -> str:
    """Read on every request, so editing editor.html only needs a browser reload."""
    with open(EDITOR_PATH, encoding="utf-8") as f:
        return f.read()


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
            return self._send(200, editor_html(), "text/html; charset=utf-8")
        if u.path == "/api/state":
            with st.lock:
                body = {"config": st.cfg, "page": st.page, "version": st.version,
                        "live_version": st.live_version,
                        "connected": st.connected, "platform": sys.platform}
            with LIVE_LOCK:
                body["front"] = LIVE["front"]
                body["recent"] = list(LIVE["recent"])
                body["np"] = LIVE["np"]
            body["sim"] = {"shows": [[k, v[1]] for k, v in SWITCHES.items()] + list(NUMBERS.items()),
                           "does": [[k, v[2]] for k, v in EVENTS.items()]}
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
            st.go_page(body.get("page", 0), hold="editor")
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
