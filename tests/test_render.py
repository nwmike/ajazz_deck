"""Render smoke tests: every key kind and side-strip type, in both themes, with and
without live data. They check for crashes, sizes, and that something was drawn."""
import time

import pytest
from ajazz_deck import common, config, device, live, render

THEMES = ["future", "classic"]
LIVE_TYPES = ["nowplaying", "weather", "cpu", "mem", "bat", "clock", "finder"]
SIDE_TYPES = ["auto", "clock", "weather", "text", "image", "none"]
CITY = {"type": "weather", "name": "Chicago, Illinois, US", "lat": 41.85, "lon": -87.65, "units": "f"}


def fill_live(title="Midnight City", dur=243.0, state="playing"):
    with live.LIVE_LOCK:
        live.LIVE.update(cpu=23, mem=61, bat=12, charging=False,
                         np={"state": state, "title": title, "artist": "M83",
                             "pos": 95.0, "dur": dur, "app": "Music", "t": time.time()},
                         finder={"path": "/Users/me/Projects/ajazz-deck/", "name": "ajazz-deck",
                                 "items": 12, "selected": 0})
    with live._weather_lock:
        live._weather[live.weather_key(CITY)] = {"temp": 38, "code": 61, "day": False,
                                                  "hi": 44, "lo": 31, "t": time.time()}


def drawn(img):
    """True if the image isn't one flat color."""
    lo, hi = zip(*img.getextrema())
    return any(h != l for l, h in zip(lo, hi))


def live_key(kind):
    live = dict(CITY) if kind == "weather" else {"type": kind}
    return {"live": live, "color": "#34d399"}


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("kind", LIVE_TYPES)
@pytest.mark.parametrize("with_data", [False, True], ids=["empty", "data"])
def test_live_keys(theme, kind, with_data):
    if with_data:
        fill_live()
    img = render.render_key(live_key(kind), theme, pos=1)
    assert img.size == (200, 200) and img.mode == "RGB"
    assert drawn(img)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("np", [
    {"title": "", "dur": 0},                                    # radio stream: no title, no length
    {"title": "A" * 300, "dur": 243.0},                         # very long title
    {"title": "Paused song", "dur": 243.0, "state": "paused"},
], ids=["empty-title", "long-title", "paused"])
def test_nowplaying_edge_cases(theme, np):
    fill_live(**np)
    assert drawn(render.render_key(live_key("nowplaying"), theme))


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", [
    {"label": "Plain"},
    {"label": "Glyph", "glyph": "home", "color": "#64748b"},
    {"glyph": "home", "show_label": False},
    {"label": "Missing icon", "icon": "does-not-exist.png"},
    {"label": "Unknown glyph", "glyph": "no-such-icon"},
    {"label": "A very long label that has to be shrunk or wrapped to fit"},
    {"label": "Bad color", "color": "not-a-color"},
    {"live": {"type": "unknown"}},
], ids=lambda k: k.get("label") or str(k))
def test_static_keys(theme, key):
    img = render.render_key(key, theme, pos=7)
    assert img.size == (200, 200)


def test_key_with_uploaded_icon(tmp_path):
    from PIL import Image
    import os
    os.makedirs(common.ICON_DIR, exist_ok=True)
    Image.new("RGB", (64, 32), "red").save(os.path.join(common.ICON_DIR, "wide.png"))
    for theme in THEMES:
        assert render.render_key({"icon": "wide.png", "label": "Wide"}, theme).size == (200, 200)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("kind", SIDE_TYPES)
@pytest.mark.parametrize("with_data", [False, True], ids=["empty", "data"])
@pytest.mark.parametrize("page", ["Home", "Music"])
def test_side_strip(theme, kind, with_data, page):
    if with_data:
        fill_live()
    side = {"type": kind, "height": 360, "text": "Hello deck", "image": "missing.png", "live": dict(CITY)}
    img = render.render_side(side, theme, page)
    assert img.size == (device.SIDE_W, 360)


def test_every_preset_page_renders():
    fill_live()
    for theme in THEMES:
        for page in config.DEFAULT_CONFIG["pages"]:
            for pos, k in page["keys"].items():
                assert drawn(render.render_key(k, theme, int(pos))), (page["name"], pos)


@pytest.mark.parametrize("value, rgb", [
    ("#00aaff", (0, 170, 255)),
    ("00aaff", (0, 170, 255)),
    ("#0af", (0, 170, 255)),
    ("red", (255, 0, 0)),
    ("#00aaff80", (0, 170, 255)),          # alpha dropped
    ("not-a-color", (1, 2, 3)),
    ("", (1, 2, 3)),
    (None, (1, 2, 3)),
    (123, (1, 2, 3)),
])
def test_hex_rgb(value, rgb):
    assert render.hex_rgb(value, (1, 2, 3)) == rgb


@pytest.mark.parametrize("theme", THEMES)
def test_bad_colors_fall_back_instead_of_failing(theme):
    k = {"label": "X", "glyph": "home", "color": "not-a-color", "glyph_color": "nope"}
    img = render.render_key(k, theme)
    assert img.getpixel((100, 5)) != (60, 10, 10), "should render normally, not the error tile"


def test_render_failure_shows_error_tile(monkeypatch, capsys):
    def boom(*a):
        raise RuntimeError("bad key")
    monkeypatch.setattr(render, "_render_key", boom)
    monkeypatch.setattr(render, "_render_side", boom)
    render._render_errors.clear()
    img = render.render_key({"label": "x"}, "future", 3)
    assert img.size == (200, 200) and img.getpixel((5, 5)) == (60, 10, 10)
    render.render_key({"label": "x"}, "future", 3)
    assert capsys.readouterr().out.count("Render error") == 1, "same error logged once"
    assert render.render_side({"height": "junk"}).size == (device.SIDE_W, 360)


FINDER_CASES = {
    "folder": {"path": "/Users/me/Projects/ajazz-deck/", "name": "ajazz-deck", "items": 12, "selected": 0},
    "selection": {"path": "/Users/me/Desktop/", "name": "Desktop", "items": 1, "selected": 3},
    "recents": {"path": "", "name": "Finder", "items": None, "selected": 0},
    "root": {"path": "/", "name": "/", "items": 9, "selected": 0},
    "long": {"path": "/Volumes/Backup Drive/" + "Very Long Folder Name With Spaces " * 3 + "/",
             "name": "Very Long Folder Name With Spaces " * 3, "items": 0, "selected": 0},
    "deep": {"path": "/Users/me/a/b/c/d/e/f/g/h/", "name": "h", "items": 2, "selected": 1},
}


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("case", FINDER_CASES)
def test_finder_key_and_side(theme, case):
    with live.LIVE_LOCK:
        live.LIVE["finder"] = FINDER_CASES[case]
    assert drawn(render.render_key(live_key("finder"), theme))
    side = render.render_side({"type": "auto", "height": 360}, theme, "Finder")
    assert side.size == (device.SIDE_W, 360) and side.getpixel((5, 5)) != (60, 10, 10)


def test_side_shows_finder_only_while_finder_data_present():
    """Same page, same settings: the strip changes when Finder info appears."""
    without = render.render_side({"type": "auto", "height": 360}, "future", "Finder")
    with live.LIVE_LOCK:
        live.LIVE["finder"] = FINDER_CASES["folder"]
    withf = render.render_side({"type": "auto", "height": 360}, "future", "Finder")
    from PIL import ImageChops
    assert ImageChops.difference(without, withf).getbbox() is not None
