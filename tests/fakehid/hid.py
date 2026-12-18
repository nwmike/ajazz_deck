"""Fake `hid` module for running ajazz_deck without hardware.

Put this folder first on sys.path. It pretends one AKP153E is attached.
  EVENTS: append 1024-byte input reports (lists of ints) to simulate key presses.
  LOG:    records ("img", target_index) and ("clear", index) for every image/clear sent.
"""
import time

EVENTS = []
LOG = []


def ack(hw_key, down):
    """Build the input report the deck sends for a key press/release."""
    return list(b"ACK\x00\x00OK\x00\x00" + bytes([hw_key, 1 if down else 0]) + b"\x00" * 20)


def enumerate(vid=0, pid=0):
    return [{"vendor_id": 0x0300, "product_id": 0x3010, "usage_page": 0xFFA0, "usage": 1,
             "interface_number": 0, "path": b"fake", "manufacturer_string": "HOTSPOTEKUSB",
             "product_string": "HOTSPOTEKUSB HID DEMO"}]


class device:
    def open_path(self, path):
        pass

    def close(self):
        pass

    def set_nonblocking(self, flag):
        pass

    def write(self, data):
        b = bytes(data)[1:]  # drop report ID
        if b.startswith(b"CRT\x00\x00BAT"):
            LOG.append(("img", b[12]))
        elif b.startswith(b"CRT\x00\x00CLE"):
            LOG.append(("clear", b[11]))
        return len(data)

    def read(self, n, timeout_ms=0):
        if EVENTS:
            return EVENTS.pop(0)
        time.sleep(timeout_ms / 1000)
        return []
