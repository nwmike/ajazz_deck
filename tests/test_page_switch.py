"""Regression test: pressing a "Go to page" key must not leave the old page's key
drawn on the new page after release. Runs device_loop against the fake hid.

    cd tests && python3 test_page_switch.py
"""
import os
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fakehid"))
sys.path.insert(0, os.path.dirname(HERE))
DATA = tempfile.mkdtemp(prefix="ajazz_test_")
os.environ["AJAZZ_DATA"] = DATA

import hid  # noqa: E402  (the fake)
import ajazz_deck as A  # noqa: E402


def main():
    cfg = A.migrate({"v": 5, "pages": [
        {"name": "Home", "keys": {"14": {"label": "MUSIC", "action": {"type": "page", "page": 1}}}},
        {"name": "Music", "keys": {"15": {"label": "HOME", "action": {"type": "page", "page": 0}}}},
    ]})
    os.makedirs(A.ICON_DIR, exist_ok=True)
    A.save_config(cfg)
    st = A.State(cfg)
    threading.Thread(target=A.device_loop, args=(st,), daemon=True).start()
    time.sleep(1.5)

    hw = A.pos_to_hw(14)
    hid.LOG.clear()
    hid.EVENTS.append(hid.ack(hw, True))
    time.sleep(0.05)
    hid.EVENTS.append(hid.ack(hw, False))
    time.sleep(1.5)

    assert st.page == 1, f"expected Music page, got {st.page}"
    last = [e for e in hid.LOG if e[1] == hw][-1]
    # Music has no key at position 14, so the last action there must be a clear.
    assert last[0] == "clear", f"stale key redrawn after page switch: {last}"
    print("ok: page switched and position 14 was cleared, not redrawn with the old key")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(DATA, ignore_errors=True)
