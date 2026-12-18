"""Render smoke tests: every key kind and side-strip type, in both themes, with and
without live data. They check for crashes, sizes, and that something was drawn."""
import time

import pytest

THEMES = ["future", "classic"]
LIVE_TYPES = ["nowplaying", "weather", "cpu", "mem", "bat", "clock"]
SIDE_TYPES = ["auto", "clock", "weather", "text", "image", "none"]
CITY = {"type": "weather", "name": "Chicago, Illinois, US", "lat": 41.85, "lon": -87.65, "units": "f"}


def fill_live(deck, title="Midnight City", dur=243.0, state="playing"):
    with deck.LIVE_LOCK:
        deck.LIVE.update(cpu=23, mem=61, bat=12, charging=False,
                         np={"state": state, "title": title, "artist": "M83",
                             "pos": 95.0, "dur": dur, "app": "Music", "t": time.time()})
    with deck._weather_lock:
        deck._weather[deck.weather_key(CITY)] = {"temp": 38, "code": 61, "day": False,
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
def test_live_keys(deck, theme, kind, with_data):
    if with_data:
        fill_live(deck)
    img = deck.render_key(live_key(kind), theme, pos=1)
    assert img.size == (200, 200) and img.mode == "RGB"
    assert drawn(img)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("np", [
    {"title": "", "dur": 0},                                    # radio stream: no title, no length
    {"title": "A" * 300, "dur": 243.0},                         # very long title
    {"title": "Paused song", "dur": 243.0, "state": "paused"},
], ids=["empty-title", "long-title", "paused"])
def test_nowplaying_edge_cases(deck, theme, np):
    fill_live(deck, **np)
    assert drawn(deck.render_key(live_key("nowplaying"), theme))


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
def test_static_keys(deck, theme, key):
    img = deck.render_key(key, theme, pos=7)
    assert img.size == (200, 200)


def test_key_with_uploaded_icon(deck, tmp_path):
    from PIL import Image
    import os
    os.makedirs(deck.ICON_DIR, exist_ok=True)
    Image.new("RGB", (64, 32), "red").save(os.path.join(deck.ICON_DIR, "wide.png"))
    for theme in THEMES:
        assert deck.render_key({"icon": "wide.png", "label": "Wide"}, theme).size == (200, 200)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("kind", SIDE_TYPES)
@pytest.mark.parametrize("with_data", [False, True], ids=["empty", "data"])
@pytest.mark.parametrize("page", ["Home", "Music"])
def test_side_strip(deck, theme, kind, with_data, page):
    if with_data:
        fill_live(deck)
    side = {"type": kind, "height": 360, "text": "Hello deck", "image": "missing.png", "live": dict(CITY)}
    img = deck.render_side(side, theme, page)
    assert img.size == (deck.SIDE_W, 360)


def test_every_preset_page_renders(deck):
    fill_live(deck)
    for theme in THEMES:
        for page in deck.DEFAULT_CONFIG["pages"]:
            for pos, k in page["keys"].items():
                assert drawn(deck.render_key(k, theme, int(pos))), (page["name"], pos)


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
def test_hex_rgb(deck, value, rgb):
    assert deck.hex_rgb(value, (1, 2, 3)) == rgb


@pytest.mark.parametrize("theme", THEMES)
def test_bad_colors_fall_back_instead_of_failing(deck, theme):
    k = {"label": "X", "glyph": "home", "color": "not-a-color", "glyph_color": "nope"}
    img = deck.render_key(k, theme)
    assert img.getpixel((100, 5)) != (60, 10, 10), "should render normally, not the error tile"


def test_render_failure_shows_error_tile(deck, monkeypatch, capsys):
    def boom(*a):
        raise RuntimeError("bad key")
    monkeypatch.setattr(deck, "_render_key", boom)
    monkeypatch.setattr(deck, "_render_side", boom)
    deck._render_errors.clear()
    img = deck.render_key({"label": "x"}, "future", 3)
    assert img.size == (200, 200) and img.getpixel((5, 5)) == (60, 10, 10)
    deck.render_key({"label": "x"}, "future", 3)
    assert capsys.readouterr().out.count("Render error") == 1, "same error logged once"
    assert deck.render_side({"height": "junk"}).size == (deck.SIDE_W, 360)
