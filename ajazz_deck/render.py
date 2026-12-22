"""Drawing keys (200x200) and the side strip (80xH): fonts, the MDI icon font, both themes."""
import json
import os
import re
import threading
import time

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont
from .common import DATA_DIR, http_get, icon_path
from .device import SIDE_W
from .live import WMO, get_weather, live_get
from .sim import NUMBERS, SWITCHES, is_sim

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
            # A word wider than a line continues on the next one, broken after / _ - . if possible.
            while d.textlength(cur, font=fnt) > max_w and len(cur) > 1:
                n = len(cur) - 1
                while n > 1 and d.textlength(cur[:n], font=fnt) > max_w:
                    n -= 1
                cut = max(cur.rfind(c, 0, n) + 1 for c in "/_-.·")
                if cut < n // 2:
                    cut = n
                lines.append(cur[:cut])
                cur = cur[cut:]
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





def fmt_time(sec):
    sec = max(0, int(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"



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

    if kind == "sim":
        return _sim_key(img, d, live.get("show"), k, future, acc, txt, sub, bg)

    if kind == "browser":
        br = live_get("browser")
        glyph, site, title = browser_view(br)
        draw_glyph(img, glyph, (S / 2, 42, 46), acc, glow)
        if site:
            fs = font(_fit_text(d, site, S - 24, 22, future), future)
            d.text((S / 2, 84), site.upper() if future else site, font=fs, fill=acc if future else (226, 232, 240),
                   anchor="mm")
        if title:
            f = font(20, future)
            lines = wrap(d, title, f, S - 24, 3)
            y = 116 if len(lines) > 1 else 128
            for i, line in enumerate(lines):
                d.text((S / 2, y + i * 24), line, font=f, fill=txt, anchor="mm")
        return img

    if kind == "xcode":
        v = xcode_view(live_get("xcode"))
        col = v["color"]
        if not future:  # classic: the key itself turns green/amber/red
            d.rectangle([0, 0, S, S], fill=mix(col, (0, 0, 0), 0.45) if v["state"] != "idle" else bg)
            col = (255, 255, 255)
        draw_glyph(img, v["glyph"], (S / 2, 54, 60), col, col if future else None)
        f = font(_fit_text(d, v["headline"], S - 24, 30, future), future)
        d.text((S / 2, 114), v["headline"].upper() if future else v["headline"], font=f, fill=txt, anchor="mm")
        detail = v["detail"]
        if detail:
            fd = font(_fit_text(d, detail, S - 24, 20, future), future)
            d.text((S / 2, 160), detail.upper() if future else detail, font=fd,
                   fill=sub if future else (226, 232, 240), anchor="mm")
        return img

    if kind == "finder":
        fi = live_get("finder")
        if not fi:
            draw_glyph(img, "folder-outline", (S / 2, 84, 70), mix(acc, (5, 8, 15), 0.4) if future else (203, 213, 225))
            d.text((S / 2, 150), "FINDER" if future else "Finder", font=font(24, future), fill=sub, anchor="mm")
            return img
        draw_glyph(img, "folder-open", (S / 2, 50, 56), acc, glow)
        f = font(_fit_text(d, max(fi["name"].split() or [" "], key=len), S - 30, 28, future), future)
        lines = wrap(d, fi["name"], f, S - 30, 2)
        y = 112 if len(lines) == 1 else 100
        for i, line in enumerate(lines):
            d.text((S / 2, y + i * 30), line, font=f, fill=txt, anchor="mm")
        if fi["selected"]:
            info = f"{fi['selected']} selected"
        elif fi["items"] is not None:
            info = f"{fi['items']} item" + ("" if fi["items"] == 1 else "s")
        else:
            info = ""
        d.text((S / 2, 170), info.upper() if future else info, font=font(20, future), fill=sub, anchor="mm")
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

    sim = live_get("sim") if kind == "auto" and is_sim(live_get("front")) else None
    if sim:
        return _side_sim(img, d, sim, y, W, H, sub, future)
    fi = live_get("finder") if kind == "auto" else None
    if fi:
        return _side_finder(img, d, fi, y, W, H, acc, sub, future)
    xc = live_get("xcode") if kind == "auto" else None
    if xc:
        return _side_xcode(img, d, xc, y, W, H, sub, future)
    br = live_get("browser") if kind == "auto" else None
    if br:
        return _side_browser(img, d, br, y, W, H, acc, sub, future)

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


def _side_finder(img, d, fi, y, W, H, acc, sub, future):
    """Side strip while Finder is in front: the folder, where it is, and what's selected."""
    b = (96, 165, 250)
    d.text((W / 2, y + 4), "FOLDER", font=font(_fit_text(d, "FOLDER", W - 6, 12, True), True), fill=b, anchor="mm")
    draw_glyph(img, "folder-open", (W / 2, y + 40, 40), b, b if future else None)
    y += 72
    longest = max(fi["name"].split() or [" "], key=len)
    f = font(max(12, min(16, _fit_text(d, longest, W - 8, 16, future))), future)
    for line in wrap(d, fi["name"], f, W - 8, 4):
        d.text((W / 2, y), line, font=f, fill="white", anchor="mm")
        y += 19
    # The folders above this one, innermost first, so the useful part survives truncation.
    home = os.path.expanduser("~")
    parent = os.path.dirname(fi["path"].rstrip("/"))
    if parent and parent != "/":
        shown = "~" + parent[len(home):] if parent == home or parent.startswith(home + "/") else parent
        crumbs = [c for c in shown.split("/") if c][::-1]
        y += 6
        fs = font(13, future)
        for c in crumbs[:5]:
            line = wrap(d, c, fs, W - 10, 1)
            d.text((W / 2, y), line[0] if line else c, font=fs, fill=sub, anchor="mm")
            y += 17
    info = []
    if fi["items"] is not None:
        info.append(f"{fi['items']} item" + ("" if fi["items"] == 1 else "s"))
    if fi["selected"]:
        info.append(f"{fi['selected']} selected")
    by = H - 18 - 18 * (len(info) - 1)
    for t in info:
        d.text((W / 2, by), t.upper() if future else t, font=font(_fit_text(d, t.upper(), W - 8, 13, future), future),
               fill=acc if "selected" in t else sub, anchor="mm")
        by += 18
    return img


XC_GREEN, XC_AMBER, XC_RED, XC_BLUE, XC_GREY = (52, 211, 153), (251, 191, 36), (248, 113, 113), (56, 189, 248), (148, 163, 184)


def ago(t):
    """'now', '5 min', '2 h', '3 d' since epoch time t."""
    s = max(0, time.time() - t)
    if s < 60:
        return "now"
    if s < 3600:
        return f"{int(s // 60)} min"
    if s < 86400:
        return f"{int(s // 3600)} h"
    return f"{int(s // 86400)} d"


def _n(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def xcode_view(xc):
    """How to show Xcode's state: glyph, color, a headline, a detail line, and a state name
    (idle / running / ok / warnings / failed / stopped)."""
    if not xc:
        return {"state": "idle", "glyph": "hammer-wrench", "color": XC_GREY, "headline": "Xcode", "detail": ""}
    if not xc.get("project"):
        return {"state": "idle", "glyph": "folder-alert-outline", "color": XC_GREY,
                "headline": "No project", "detail": ""}
    if xc.get("running"):
        word = {"build": "Building", "run": "Running", "test": "Testing", "clean": "Cleaning"}.get(xc.get("action"), "Working")
        return {"state": "running", "glyph": "progress-wrench", "color": XC_BLUE,
                "headline": word, "detail": xc.get("scheme") or xc["project"]}
    last = xc.get("last")
    if not last:
        return {"state": "idle", "glyph": "hammer-wrench", "color": XC_GREY,
                "headline": "No builds", "detail": xc["project"]}
    verb = (last["title"].split() or ["Build"])[0]       # Build / Test / Analyze / Clean
    when = ago(last["finished"])
    when = "just now" if when == "now" else f"{when} ago"
    if last["errors"] or last["status"] == "E":
        return {"state": "failed", "glyph": "close-circle", "color": XC_RED,
                "headline": _n(last["errors"], "error") if last["errors"] else f"{verb} failed", "detail": when}
    if last["test_failures"]:
        return {"state": "failed", "glyph": "close-circle", "color": XC_RED,
                "headline": f"{last['test_failures']} failed", "detail": when}
    if last["status"] == "W" or last["warnings"]:
        return {"state": "warnings", "glyph": "alert", "color": XC_AMBER,
                "headline": _n(last["warnings"], "warning"), "detail": when}
    if last["status"] == "S":
        return {"state": "ok", "glyph": "check-circle", "color": XC_GREEN, "headline": f"{verb} OK", "detail": when}
    return {"state": "stopped", "glyph": "cancel", "color": XC_GREY, "headline": f"{verb} stopped", "detail": when}


def _side_xcode(img, d, xc, y, W, H, sub, future):
    """Side strip while Xcode is in front: project, scheme, last result, counts, age."""
    v = xcode_view(xc)
    col = v["color"]
    d.text((W / 2, y + 4), "BUILD", font=font(_fit_text(d, "BUILD", W - 6, 12, True), True), fill=col, anchor="mm")
    draw_glyph(img, v["glyph"], (W / 2, y + 40, 40), col, col if future else None)
    y += 72
    for line in wrap(d, v["headline"].upper() if future else v["headline"], font(15, future), W - 8, 2):
        d.text((W / 2, y), line, font=font(15, future), fill="white", anchor="mm")
        y += 19
    y += 8
    names = [xc["project"]] if xc.get("project") else []
    if xc.get("project") and xc.get("scheme") and xc["scheme"] != xc["project"]:
        names.append(xc["scheme"])
    for name in names:
        for line in wrap(d, name, font(13, future), W - 10, 2):
            d.text((W / 2, y), line, font=font(13, future), fill=sub, anchor="mm")
            y += 17
    last = xc.get("last")
    info = []
    if last and not xc.get("running"):
        if last["errors"]:
            info.append((_n(last["errors"], "error"), XC_RED))
        if last["warnings"]:
            info.append((_n(last["warnings"], "warning"), XC_AMBER))
        if last["test_failures"]:
            info.append((_n(last["test_failures"], "test") + " failed", XC_RED))
        took = last["finished"] - last["started"]
        if took >= 1:
            info.append((f"took {int(took)} s" if took < 120 else f"took {int(took // 60)} min", sub))
        info.append((v["detail"], sub))
    by = H - 18 - 18 * (len(info) - 1)
    for t, c in info:
        tt = t.upper() if future else t
        d.text((W / 2, by), tt, font=font(_fit_text(d, tt, W - 8, 13, future), future), fill=c, anchor="mm")
        by += 18
    return img


# Site -> icon, matched on whole hostname labels (the editor has a similar list for "open" keys).
SITE_GLYPHS = [("github", "github"), ("youtube", "youtube"), ("mail.google", "gmail"), ("gmail", "gmail"),
               ("calendar.google", "calendar"), ("docs.google", "file-document-outline"),
               ("spotify", "spotify"), ("reddit", "reddit"), ("netflix", "netflix"), ("twitch", "twitch"),
               ("slack", "slack"), ("discord", "message-text-outline"), ("amazon", "shopping"),
               ("maps", "map-marker"), ("wikipedia", "wikipedia"), ("stackoverflow", "stack-overflow"),
               ("apple.com", "apple"), ("linkedin", "linkedin"), ("twitter.com", "twitter"), ("x.com", "twitter"),
               ("claude", "robot-happy-outline"), ("chatgpt", "robot-happy-outline"), ("google", "google")]
BROWSER_GLYPHS = {"Safari": "apple-safari", "Google Chrome": "google-chrome", "Firefox": "firefox"}


def short_site(host):
    """'app.example.tech' -> 'example.tech'; keeps 'bbc.co.uk' whole."""
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    keep = 3 if len(parts[-2]) <= 3 and len(parts[-1]) == 2 else 2   # co.uk, com.au ...
    return ".".join(parts[-keep:])


def browser_view(br):
    """(glyph, site, title) to show for the front browser tab."""
    if not br:
        return "web", "", ""
    if br.get("private"):
        return "incognito", "Private", ""
    url = br.get("url") or ""
    if not url:
        return BROWSER_GLYPHS.get(br.get("browser"), "web"), br.get("browser", ""), ""
    host = "." + (br.get("site") or "").lower() + "."
    glyph = next((g for key, g in SITE_GLYPHS if f".{key}." in host), "web")   # whole labels: x.com != dropbox.com
    return glyph, short_site(br.get("site") or ""), br.get("title") or ""


def _sim_key(img, d, show, k, future, acc, txt, sub, bg):
    """A Flight Simulator key: a switch that lights up when on, or a value."""
    S = 200
    sim = live_get("sim") or {}
    val = sim.get(show)
    if show in SWITCHES:
        glyph, label = SWITCHES[show]
        on = bool(val)
        dim = (71, 85, 105)
        if future:
            col, cap = (acc, txt) if on else (dim, sub)
        else:   # classic: the whole key lights up
            d.rectangle([0, 0, S, S], fill=bg if on else (30, 36, 48))
            col, cap = ((255, 255, 255),) * 2 if on else ((100, 116, 139),) * 2
        draw_glyph(img, glyph, (S / 2, 76, 84), col, col if future and on else None)
        text = label.upper() if future else label
        d.text((S / 2, 142), text, font=font(_fit_text(d, text, S - 28, 28, future), future), fill=cap, anchor="mm")
        state = "--" if val is None else "ON" if on else "OFF"
        d.text((S / 2, 172), state, font=font(20, future), fill=cap, anchor="mm")
        return img
    label = NUMBERS.get(show, show or "Flight Simulator")
    unit, frac = "", None
    if val is None:
        big = "--"
    elif show == "flaps":
        big, top = "UP" if val == 0 else f"{val:.0f}", sim.get("flaps_max")
        unit, frac = (f"of {top:.0f}", val / top) if top else ("", None)
    elif show == "fuel":
        top = sim.get("fuel_max")
        big, unit = f"{val:.0f}", "gal"
        frac = val / top if top else None
    elif show == "heading":
        big = f"{int(val) % 360 or 360:03d}°"
    elif show == "trim":
        big = f"{val:+.0f}%" if val else "0%"
    else:
        big = f"{val:,.0f}"
        unit = {"airspeed": "kt", "altitude": "ft", "vspeed": "ft/min"}.get(show, "")
    cap = label.upper() if future else label
    d.text((S / 2, 38), cap, font=font(_fit_text(d, cap, S - 28, 26, future), future), fill=sub, anchor="mm")
    d.text((S / 2, 96), big, font=font(_fit_text(d, big, S - 28, 62, future), future), fill=txt, anchor="mm")
    if unit:
        d.text((S / 2, 140), unit, font=font(22, future), fill=sub, anchor="mm")
    if frac is not None:
        low = show == "fuel" and frac < 0.15
        frac = max(0.0, min(1.0, frac))
        d.rounded_rectangle([28, 162, S - 28, 174], radius=6, fill=mix(bg, (0, 0, 0), 0.4))
        if frac:
            d.rounded_rectangle([28, 162, 28 + max(12, (S - 56) * frac), 174], radius=6,
                                fill=(248, 113, 113) if low else acc)
    return img


def _side_sim(img, d, sim, y, W, H, sub, future):
    """Side strip while flying: speed, altitude, heading, climb. Turns red on a stall warning."""
    if sim.get("stall") and not sim.get("on_ground"):
        d.rectangle([0, y - 8, W, y + 22], fill=(220, 38, 38))
        d.text((W / 2, y + 7), "STALL", font=font(22, True), fill="white", anchor="mm")
    else:
        d.text((W / 2, y + 4), "FLIGHT", font=font(12, True), fill=(56, 189, 248), anchor="mm")
    y += 38
    num = lambda k, f: "--" if sim.get(k) is None else f(sim[k])
    step = (H - 24 - y) / 3.4
    for label, text in (("KT", num("airspeed", lambda v: f"{v:.0f}")),
                        ("FT", num("altitude", lambda v: f"{v:,.0f}")),
                        ("HDG", num("heading", lambda v: f"{int(v) % 360 or 360:03d}°")),
                        ("FT/MIN", num("vspeed", lambda v: f"{v:+,.0f}" if v else "0"))):
        d.text((W / 2, y), label, font=font(12, True), fill=sub, anchor="mm")
        d.text((W / 2, y + 22), text, font=font(_fit_text(d, text, W - 8, 26, future), future), fill="white", anchor="mm")
        y += step
    return img


def _side_browser(img, d, br, y, W, H, acc, sub, future):
    """Side strip while a browser is in front: the tab's site and as much title as fits."""
    glyph, site, title = browser_view(br)
    d.text((W / 2, y + 4), "TAB", font=font(_fit_text(d, "TAB", W - 6, 12, True), True), fill=acc, anchor="mm")
    draw_glyph(img, glyph, (W / 2, y + 40, 40), acc, acc if future else None)
    y += 72
    if site:
        fs = font(_fit_text(d, site, W - 8, 14, future), future)
        d.text((W / 2, y), site.upper() if future else site, font=fs, fill=acc, anchor="mm")
        y += 24
    if title:
        f = font(14, future)
        for line in wrap(d, title, f, W - 8, max(1, (H - 40 - y) // 18)):
            d.text((W / 2, y), line, font=f, fill="white", anchor="mm")
            y += 18
    name = br.get("browser", "")
    if name:
        d.text((W / 2, H - 14), name.upper() if future else name,
               font=font(_fit_text(d, name, W - 8, 12, future), future), fill=(100, 116, 139), anchor="mm")
    return img
