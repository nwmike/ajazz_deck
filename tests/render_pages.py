"""Render every page (keys + side strip) in both themes to PNGs, no hardware needed.

    cd tests && python3 render_pages.py out/            # uses a fresh default config
    python3 render_pages.py out/ path/to/config.json    # render a real config

Live data is faked (a playing track, CPU/mem, Chicago weather) so live keys show content.
Needs the icon font: either network access to jsdelivr, or mdi.ttf + names.json copied into
$AJAZZ_DATA/mdi/ beforehand.
"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fakehid"))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("AJAZZ_DATA", tempfile.mkdtemp(prefix="ajazz_render_"))

from PIL import Image  # noqa: E402
from ajazz_deck import apps, config, live, render  # noqa: E402

KEY, GAP, PAD, SIDE_W = 104, 14, 26, 62


def fake_live():
    with live.LIVE_LOCK:
        live.LIVE.update(cpu=23, mem=61, bat=84, charging=True,
                      np={"state": "playing", "title": "Midnight City", "artist": "M83",
                          "pos": 95.0, "dur": 243.0, "app": "Music", "t": time.time()},
                      )


# App-specific live data exists only while that app is in front, so fake it per page.
APP_LIVE = {
    "browsing": {"browser": {"browser": "Safari", "url": "https://github.com/nwmike/ajazz_deck/pulls",
                             "title": "Pull requests · nwmike/ajazz_deck", "site": "github.com",
                             "private": False}},
    "finder": {"finder": {"path": os.path.expanduser("~/Projects/ajazz-deck/"), "name": "ajazz-deck",
                          "items": 12, "selected": 2}},
    "xcode": {"xcode": {"project": "Dronewars", "path": "/x/Dronewars.xcodeproj", "scheme": "Dronewars",
                        "running": False, "action": None,
                        "last": {"title": "Build Dronewars", "status": "W", "errors": 0, "warnings": 2,
                                 "test_failures": 0, "started": time.time() - 380, "finished": time.time() - 335}}},
}


APP_LIVE["flight"] = {"front": "FlightSimulator2024", "sim": dict(
    airspeed=104, altitude=3480, heading=274, vspeed=-320, stall=0, on_ground=0, flaps=1, flaps_max=3, trim=4,
    fuel=38.2, fuel_max=56, parking_brake=0, landing_light=1, taxi_light=0, nav_light=1, strobe_light=1,
    beacon_light=1, fuel_pump=1, pitot_heat=0)}


def set_app_live(page_name):
    with live.LIVE_LOCK:
        live.LIVE.update({k: None for k in ('finder', 'xcode', 'browser', 'sim')}, front="")
        live.LIVE.update(APP_LIVE.get(page_name.lower(), {}))
    live._weather[(41.85, -87.65, "f")] = {"temp": 38, "code": 61, "day": True, "hi": 44, "lo": 31, "t": time.time()}


def deck_image(cfg, page, theme):
    set_app_live(cfg["pages"][page].get("name", ""))
    W = PAD * 2 + 5 * KEY + 4 * GAP + 16 + SIDE_W
    H = PAD * 2 + 3 * KEY + 2 * GAP
    im = Image.new("RGB", (W, H), "#e9e6df")
    keys = cfg["pages"][page].get("keys", {})
    for pos in range(1, 16):
        r, c = divmod(pos - 1, 5)
        k = keys.get(str(pos))
        tile = render.render_key(k, theme, pos) if k else Image.new("RGB", (200, 200), (5, 8, 15))
        im.paste(tile.resize((KEY, KEY)), (PAD + c * (KEY + GAP), PAD + r * (KEY + GAP)))
    side = render.render_side(cfg.get("side", {}), theme, cfg["pages"][page].get("name", ""))
    im.paste(side.resize((SIDE_W, 3 * KEY + 2 * GAP)), (PAD + 5 * (KEY + GAP) - GAP + 16, PAD))
    return im


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "out"
    os.makedirs(out, exist_ok=True)
    if len(sys.argv) > 2:
        with open(sys.argv[2]) as f:
            cfg = config.migrate(json.load(f))
    else:
        cfg = config.migrate(json.loads(json.dumps(config.DEFAULT_CONFIG)))
    if not any(p["name"] == "Flight" for p in cfg["pages"]) and len(sys.argv) <= 2:
        cfg["pages"].append(json.loads(json.dumps(config.FLIGHT_PAGE)))   # Windows only, but show it
    cfg["side"].setdefault("live", {"type": "weather", "name": "Chicago, Illinois, US",
                                     "lat": 41.85, "lon": -87.65, "units": "f"})
    render.mdi_names()
    fake_live()
    for theme in ("future", "classic"):
        for i, p in enumerate(cfg["pages"]):
            path = os.path.join(out, f"{theme}_{i}_{apps.safe_name(p.get('name', 'page'))}.png")
            deck_image(cfg, i, theme).save(path)
            print(path)


if __name__ == "__main__":
    main()
