"""Regression test: pressing a "Go to page" key must not leave the old page's key
drawn on the new page after release. Runs device_loop against the fake hid."""
import os
import threading
import time
from ajazz_deck import common, config, device, runner, state as state_mod


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_release_after_page_switch_clears_key(fake_hid):
    cfg = config.migrate({"v": 5, "pages": [
        {"name": "Home", "keys": {"14": {"label": "MUSIC", "action": {"type": "page", "page": 1}}}},
        {"name": "Music", "keys": {"15": {"label": "HOME", "action": {"type": "page", "page": 0}}}},
    ]})
    os.makedirs(common.ICON_DIR, exist_ok=True)
    config.save_config(cfg)
    st = state_mod.State(cfg)
    threading.Thread(target=runner.device_loop, args=(st,), daemon=True).start()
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
