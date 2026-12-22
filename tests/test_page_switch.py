"""Regression test: pressing a "Go to page" key must not leave the old page's key
drawn on the new page after release. Runs device_loop against the fake hid."""
import os
import threading
import time

import pytest
from ajazz_deck import common, config, device, runner, state as state_mod


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def run_deck():
    """Start device_loop for a State; stopped afterwards, so it can't eat a later test's events."""
    started = []

    def start(st):
        t = threading.Thread(target=runner.device_loop, args=(st,), daemon=True)
        started.append((st, t))
        t.start()
    yield start
    for st, t in started:
        st.stopped = True
        t.join(5)


def test_release_after_page_switch_clears_key(fake_hid, run_deck):
    cfg = config.migrate({"v": 5, "pages": [
        {"name": "Home", "keys": {"14": {"label": "MUSIC", "action": {"type": "page", "page": 1}}}},
        {"name": "Music", "keys": {"15": {"label": "HOME", "action": {"type": "page", "page": 0}}}},
    ]})
    os.makedirs(common.ICON_DIR, exist_ok=True)
    config.save_config(cfg)
    st = state_mod.State(cfg)
    run_deck(st)
    assert wait_for(lambda: st.connected and not st.dirty), "first paint never finished"

    hw = device.pos_to_hw(14)
    fake_hid.LOG.clear()
    fake_hid.EVENTS.append(fake_hid.ack(hw, True))
    time.sleep(0.05)
    fake_hid.EVENTS.append(fake_hid.ack(hw, False))
    assert wait_for(lambda: st.page == 1), f"expected Music page, got {st.page}"
    # Let the repaint and the release handling run.
    assert wait_for(lambda: not fake_hid.EVENTS and not st.dirty)
    time.sleep(0.5)

    last = [e for e in fake_hid.LOG if e[1] == hw][-1]
    # Music has no key at position 14, so the last thing sent there must be a clear.
    assert last[0] == "clear", f"stale key redrawn after page switch: {last}"


def test_double_press_on_home_stays_home(fake_hid, run_deck):
    """Home is key 15 on app pages; key 15 on the first page is often another page key.
    The second press of a double press must not trigger that one."""
    cfg = config.migrate({"v": config.DEFAULT_CONFIG["v"], "pages": [
        {"name": "Home", "keys": {"15": {"label": "MUSIC", "action": {"type": "page", "page": 1}}}},
        {"name": "Music", "keys": {"15": {"label": "HOME", "action": {"type": "page", "page": 0}}}},
    ]})
    os.makedirs(common.ICON_DIR, exist_ok=True)
    config.save_config(cfg)
    st = state_mod.State(cfg)
    st.page = 1
    run_deck(st)
    assert wait_for(lambda: st.connected and not st.dirty), "first paint never finished"
    time.sleep(0.2)

    hw = device.pos_to_hw(15)
    for down in (True, False, True, False):   # all queued: the second lands mid-repaint
        fake_hid.EVENTS.append(fake_hid.ack(hw, down))
    assert wait_for(lambda: not fake_hid.EVENTS and st.page == 0)
    time.sleep(0.3)
    assert st.page == 0

    time.sleep(runner.BOUNCE + 0.2)           # a separate, later press works normally
    fake_hid.EVENTS.append(fake_hid.ack(hw, True))
    fake_hid.EVENTS.append(fake_hid.ack(hw, False))
    assert wait_for(lambda: st.page == 1)


def test_failed_write_reconnects_and_repaints(fake_hid, run_deck, monkeypatch):
    """hidapi returns -1 for a failed write; that must not leave a half-drawn deck."""
    monkeypatch.setattr(runner.time, "sleep", lambda s, real=time.sleep: real(min(s, 0.05)))
    cfg = config.migrate({"v": config.DEFAULT_CONFIG["v"], "pages": [{"name": "Home", "keys": {"1": {"label": "A"}}}]})
    os.makedirs(common.ICON_DIR, exist_ok=True)
    config.save_config(cfg)
    st = state_mod.State(cfg)
    real, fail = fake_hid.device.write, [True]
    monkeypatch.setattr(fake_hid.device, "write",
                        lambda self, d: -1 if b"BAT" in bytes(d)[:12] and fail and fail.pop() else real(self, d))
    run_deck(st)
    assert wait_for(lambda: ("img", device.pos_to_hw(1)) in fake_hid.LOG)
    assert not fail and st.connected
