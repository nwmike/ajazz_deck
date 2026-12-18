"""Shared setup: fake hid, throwaway settings folder, icon font, clean live data.

Runs before any test module imports the ajazz_deck package, so it picks up the fake `hid`
and the temporary AJAZZ_DATA instead of your real settings. Tests import the module that
owns a name (`from ajazz_deck import config`) and monkeypatch it where it is looked up,
e.g. runner.Deck, not device.Deck.
"""
import copy
import os
import shutil
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fakehid"))
sys.path.insert(0, os.path.dirname(HERE))

DATA = tempfile.mkdtemp(prefix="ajazz_test_")
os.environ["AJAZZ_DATA"] = DATA


def _seed_icon_font():
    """Reuse an icon font already on this machine, so tests work offline.
    Without one, ajazz_deck downloads it on first use (needs network)."""
    for d in (os.path.expanduser("~/Library/Application Support/AjazzDeck/mdi"),
              os.path.join(os.environ.get("APPDATA", ""), "AjazzDeck", "mdi"),
              os.path.expanduser("~/.config/AjazzDeck/mdi")):
        if os.path.exists(os.path.join(d, "mdi.ttf")) and os.path.exists(os.path.join(d, "names.json")):
            shutil.copytree(d, os.path.join(DATA, "mdi"))
            return


_seed_icon_font()

from ajazz_deck import live  # noqa: E402
import hid  # noqa: E402  (the fake)

_LIVE0 = copy.deepcopy(live.LIVE)


@pytest.fixture
def fake_hid():
    hid.LOG.clear()
    hid.EVENTS.clear()
    yield hid
    hid.LOG.clear()
    hid.EVENTS.clear()


@pytest.fixture(autouse=True)
def clean_live():
    """Each test starts with no live data (nothing playing, no weather)."""
    with live.LIVE_LOCK:
        live.LIVE.clear()
        live.LIVE.update(copy.deepcopy(_LIVE0))
    with live._weather_lock:
        live._weather.clear()
    yield


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(DATA, ignore_errors=True)
