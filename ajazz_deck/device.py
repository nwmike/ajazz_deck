"""The AKP153E over USB HID: key numbering and the Deck class. See docs/PROTOCOL.md."""
import io
import threading

import hid
from PIL import Image

VENDOR_ID, PRODUCT_ID = 0x0300, 0x3010
PACKET_SIZE = 1024        # AKP153E needs 1024-byte packets
KEY_PX = 100              # measured: 100x100 fills a key
ROTATE = 90               # pre-rotation so images appear upright
SIDE_INDEX = 16           # side strip = one tall image at index 16
SIDE_W = 80
PREFIX = b"CRT\x00\x00"
MAX_JPEG = 9 * 1024       # the deck garbles the end of images over about 10 KB


def pos_to_hw(pos: int) -> int:
    """Reading-order position (1 = top-left) -> hardware key number."""
    row, col = divmod(pos - 1, 5)
    return (4 - col) * 3 + row + 1


HW_TO_POS = {pos_to_hw(p): p for p in range(1, 16)}



def encode_jpeg(img: Image.Image) -> bytes:
    """JPEG at quality 90, or as much lower as it takes to fit MAX_JPEG."""
    for quality in range(90, 5, -5):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality)
        if buf.tell() <= MAX_JPEG:
            break
    return buf.getvalue()


class Deck:
    def __init__(self):
        entries = [d for d in hid.enumerate(VENDOR_ID, PRODUCT_ID)
                   if d.get("usage_page") == 0xFFA0]
        entries.sort(key=lambda d: d.get("usage") != 0x0001)
        last_err = None
        for e in entries:
            try:
                self.dev = hid.device()
                self.dev.open_path(e["path"])
                break
            except OSError as err:
                last_err = err
        else:
            raise OSError(f"deck not found or busy ({last_err})")
        self.lock = threading.Lock()

    def _write(self, packet: bytes):
        # hidapi reports a failed write by returning -1, not by raising. Carrying on after a
        # lost image packet leaves the deck out of step (blank), so make the caller reconnect.
        if self.dev.write(packet) < 0:
            raise OSError("USB write failed")

    def _send(self, payload: bytes):
        with self.lock:
            self._write(b"\x00" + payload.ljust(PACKET_SIZE, b"\x00")[:PACKET_SIZE])

    def cmd(self, name: bytes, args: bytes = b""):
        self._send(PREFIX + name + args)

    def wake(self):            self.cmd(b"DIS")
    def flush(self):           self.cmd(b"STP")
    def heartbeat(self):       self.cmd(b"CONNECT")
    def brightness(self, pct): self.cmd(b"LIG", b"\x00\x00" + bytes([max(0, min(100, int(pct)))]))
    def clear(self, hw=0xFF):  self.cmd(b"CLE", b"\x00\x00\x00" + bytes([hw]))

    def set_image(self, hw: int, img: Image.Image, size=None):
        size = size or (KEY_PX, KEY_PX)
        img = img.convert("RGB").resize(size, Image.LANCZOS).rotate(ROTATE, expand=True)
        data = encode_jpeg(img)
        with self.lock:
            head = PREFIX + b"BAT" + len(data).to_bytes(4, "big") + bytes([hw])
            self._write(b"\x00" + head.ljust(PACKET_SIZE, b"\x00"))
            for i in range(0, len(data), PACKET_SIZE):
                self._write(b"\x00" + data[i:i + PACKET_SIZE].ljust(PACKET_SIZE, b"\x00"))

    def read_pending(self):
        """Key events already waiting (pressed while we were busy drawing)."""
        out = []
        for _ in range(64):
            data = bytes(self.dev.read(PACKET_SIZE, 1) or b"")
            if not data:
                break
            ev = self._key_event(data)
            if ev:
                out.append(ev)
        return out

    def read_key(self, timeout_ms=100):
        return self._key_event(bytes(self.dev.read(PACKET_SIZE, timeout_ms) or b""))

    @staticmethod
    def _key_event(data):
        if data.startswith(b"ACK") and len(data) > 10 and data[9] in HW_TO_POS:
            return HW_TO_POS[data[9]], data[10] == 1
        return None

    def close(self):
        try:
            self.dev.close()
        except Exception:
            pass
