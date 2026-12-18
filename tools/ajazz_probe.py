#!/usr/bin/env python3
"""
ajazz_probe.py - starter tool for the Ajazz AKP153E (and similar Mirabox/HotSpot decks)

Works on macOS and Windows 11. No vendor driver needed.

Setup:
    pip install hidapi pillow

Usage:
    python ajazz_probe.py list                 # show matching HID devices
    python ajazz_probe.py listen               # print key presses (Ctrl+C to quit)
    python ajazz_probe.py bright 50            # set brightness 0-100
    python ajazz_probe.py clear                # blank all keys
    python ajazz_probe.py image 1 icon.png     # EXPERIMENTAL: put an image on key 1

Close the vendor app first; it holds the device open.

The protocol notes below come from community work on the original AKP153
(ZCube's gist, the mirajazz Rust library). The E revision may differ, so
`listen` prints raw bytes too. If the decoded output looks wrong, the raw dump
is what to compare against.
"""
import sys
import time
import io

try:
    import hid
except ImportError:
    sys.exit("Missing dependency: pip install hidapi")

# USB IDs. 0x0300:0x3010 is what an AKP153E reported in the wild;
# run `list` to see what yours reports and edit if needed.
VENDOR_ID = 0x0300
PRODUCT_ID = 0x3010

# Output report size. Original AKP153 uses 512; some newer units use 1024.
# If commands do nothing, try 1024.
import os
PACKET_SIZE = int(os.environ.get("PACKET", "1024"))  # e.g. PACKET=1024 python3 ...

PREFIX = b"CRT\x00\x00"

# Physical layout, measured on an AKP153E. Hardware numbers run down the
# columns starting at the top-RIGHT:
#     13 10  7  4  1
#     14 11  8  5  2
#     15 12  9  6  3
# "Position" below means reading order: 1 = top-left ... 15 = bottom-right.
def pos_to_hw(pos: int) -> int:
    row, col = divmod(pos - 1, 5)
    return (4 - col) * 3 + row + 1

HW_TO_POS = {pos_to_hw(p): p for p in range(1, 16)}


def find_devices():
    return [d for d in hid.enumerate() if d["vendor_id"] == VENDOR_ID]


def open_device():
    devs = [d for d in find_devices() if d["product_id"] == PRODUCT_ID]
    if not devs:
        sys.exit(f"No device {VENDOR_ID:04x}:{PRODUCT_ID:04x} found. Run `list`.")
    # Some decks expose several interfaces; prefer the vendor-defined one.
    devs.sort(key=lambda d: d.get("usage_page", 0) < 0xFF00)
    dev = hid.device()
    dev.open_path(devs[0]["path"])
    return dev


def send(dev, payload: bytes):
    """Send one output report, zero-padded. Leading 0x00 = report ID."""
    pkt = payload.ljust(PACKET_SIZE, b"\x00")[:PACKET_SIZE]
    dev.write(b"\x00" + pkt)


def cmd(dev, name: bytes, args: bytes = b""):
    send(dev, PREFIX + name + args)


def wake(dev):
    cmd(dev, b"DIS")  # wake display / take control from idle logo


def set_brightness(dev, pct: int):
    cmd(dev, b"LIG", b"\x00\x00" + bytes([max(0, min(100, pct))]))


def clear(dev, key: int = 0xFF):
    cmd(dev, b"CLE", b"\x00\x00\x00" + bytes([key]))  # 0xFF = all keys


def flush(dev):
    cmd(dev, b"STP")  # commit pending changes to the screens


def set_image(dev, key: int, path: str, size=(85, 85), rotate=180):
    """EXPERIMENTAL. Key size and rotation are guesses for the 153 family."""
    from PIL import Image
    img = Image.open(path).convert("RGB").resize(size).rotate(rotate, expand=True)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    data = buf.getvalue()
    cmd(dev, b"BAT", len(data).to_bytes(4, "big") + bytes([key]))
    for i in range(0, len(data), PACKET_SIZE):
        send(dev, data[i:i + PACKET_SIZE])
    flush(dev)


def listen(_dev=None):
    """Open EVERY interface of the deck and print whatever arrives on any of them."""
    entries = [d for d in hid.enumerate()
               if d["vendor_id"] == VENDOR_ID and d["product_id"] == PRODUCT_ID]
    handles = []
    for i, d in enumerate(entries):
        tag = f"#{i} page={d.get('usage_page', 0):04x} usage={d.get('usage', 0):04x}"
        h = hid.device()
        try:
            h.open_path(d["path"])
            h.set_nonblocking(True)
            handles.append((tag, h))
            print(f"opened {tag}")
        except OSError as e:
            print(f"could not open {tag}: {e}")
    if not handles:
        sys.exit("Could not open any interface.")

    # Some firmware only reports keys after the host has 'taken over' the screen.
    for _, h in handles:
        try:
            wake(h)
            flush(h)
        except OSError:
            pass

    print("Listening on all interfaces. Press keys (Ctrl+C to quit).")
    try:
        while True:
            got = False
            for tag, h in handles:
                data = bytes(h.read(PACKET_SIZE) or b"")
                if not data:
                    continue
                got = True
                raw = data[:16].hex(" ")
                if data.startswith(b"ACK") and len(data) > 10:
                    key, state = data[9], data[10]
                    label = {1: "down", 0: "up"}.get(state, f"state={state}")
                    pos = HW_TO_POS.get(key, "?")
                    r, c = ((pos - 1) // 5 + 1, (pos - 1) % 5 + 1) if pos != "?" else ("?", "?")
                    print(f"position {pos:>2} (row {r}, col {c}) {label:4s}  [hw key {key}]")
                else:
                    print(f"{tag}: report | raw: {raw}")
            if not got:
                time.sleep(0.01)
    finally:
        for _, h in handles:
            h.close()


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    action = sys.argv[1]

    if action == "list":
        found = find_devices()
        if not found:
            print(f"No HID devices with vendor ID {VENDOR_ID:04x}. Listing all:")
            found = hid.enumerate()
        for d in found:
            print(f"{d['vendor_id']:04x}:{d['product_id']:04x} "
                  f"usage_page={d.get('usage_page', 0):04x} "
                  f"iface={d.get('interface_number')} "
                  f"{d.get('manufacturer_string')} / {d.get('product_string')}")
        return

    if action == "listen":
        try:
            listen()
        except KeyboardInterrupt:
            pass
        return

    dev = open_device()
    try:
        wake(dev)
        if action == "bright":
            set_brightness(dev, int(sys.argv[2]))
        elif action == "side":
            # Guess-and-check for the side screen: send a big numbered tile to
            # key indices beyond the 15 normal keys, one at a time.
            from PIL import ImageDraw, ImageFont
            px = int(sys.argv[2]) if len(sys.argv) > 2 else 85
            colors = ["#dc2626", "#16a34a", "#2563eb", "#ca8a04", "#9333ea",
                      "#0891b2", "#db2777", "#65a30d", "#ea580c", "#475569"]
            for n, idx in enumerate([0] + list(range(16, 25)) + [0x40, 0x80]):
                from PIL import Image as _I
                img = _I.new("RGB", (200, 200), colors[n % len(colors)])
                d = ImageDraw.Draw(img)
                try:
                    f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 110)
                except OSError:
                    f = ImageFont.load_default()
                d.text((100, 100), str(idx), font=f, fill="white", anchor="mm")
                tmp = f"_side_{idx}.png"
                img.save(tmp)
                print(f"sending index {idx} ({colors[n % len(colors)]}) ...")
                set_image(dev, idx, tmp, size=(px, px), rotate=90)
                os.remove(tmp)
                time.sleep(1.5)
            print("done - note which numbers/colors showed up on the side screen")
        elif action == "sizes":
            # Size test on the center key, one size at a time (overflow from big
            # sizes spills into neighbours, so each size gets a fresh screen).
            # Watch for the size whose yellow frame meets all 4 edges of the key.
            # Optional: sizes 90 110  (start, end)
            from PIL import Image as _I, ImageDraw, ImageFont
            lo = int(sys.argv[2]) if len(sys.argv) > 2 else 85
            hi = int(sys.argv[3]) if len(sys.argv) > 3 else 120
            try:
                f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 30)
            except OSError:
                f = ImageFont.load_default()
            for S in range(lo, hi + 1, 5):
                img = _I.new("RGB", (S, S), "#1e3a8a")
                d = ImageDraw.Draw(img)
                d.rectangle([0, 0, S - 1, S - 1], outline="#facc15", width=3)
                d.text((S / 2, S / 2), str(S), font=f, fill="white", anchor="mm")
                tmp = f"_size_{S}.png"
                img.save(tmp)
                clear(dev)
                flush(dev)
                set_image(dev, pos_to_hw(8), tmp, size=(S, S), rotate=90)
                flush(dev)
                os.remove(tmp)
                input(f"size {S}: frame fits? (Enter for next) ")
        elif action == "ruler":
            # Measure a screen: send a big grid with pixel labels; whatever
            # numbers are visible at the right and bottom edges = real size.
            # Usage: ruler 16 [size]   (index 16 = top side section; try a key too)
            from PIL import Image as _I, ImageDraw, ImageFont
            # Size can be "160" or "WxH", e.g. ruler 16 80x420
            idx = int(sys.argv[2]) if len(sys.argv) > 2 else 16
            spec = sys.argv[3] if len(sys.argv) > 3 else "160"
            W, H = (map(int, spec.lower().split("x")) if "x" in spec.lower()
                    else (int(spec), int(spec)))
            img = _I.new("RGB", (W, H), "black")
            d = ImageDraw.Draw(img)
            try:
                f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 11)
            except OSError:
                f = ImageFont.load_default()
            for v in range(0, max(W, H), 10):
                col = "#ef4444" if v % 50 == 0 else "#444444"
                if v < W: d.line([(v, 0), (v, H)], fill=col)
                if v < H: d.line([(0, v), (W, v)], fill=col)
            for v in range(20, W, 20):
                d.text((v + 1, 1), str(v), font=f, fill="#facc15")       # width, along top
            for v in range(20, H, 20):
                d.text((W // 2 - 8, v + 1), str(v), font=f, fill="#22d3ee")  # height, down the middle
            d.rectangle([0, 0, 5, 5], fill="white")                      # top-left marker
            d.rectangle([W - 6, H - 6, W - 1, H - 1], fill="#22c55e")    # bottom-right marker
            tmp = "_ruler.png"
            img.save(tmp)
            print(f"sending {W}x{H} ruler to index {idx}")
            set_image(dev, idx, tmp, size=(W, H), rotate=90)
            os.remove(tmp)
        elif action == "fill":
            # Send the same image to every hardware key 1-15, so key mapping
            # can't hide the result. Optional size: fill icon.png 100
            px = int(sys.argv[3]) if len(sys.argv) > 3 else 85
            print(f"packet={PACKET_SIZE} size={px}x{px}")
            for hw in range(1, 16):
                set_image(dev, hw, sys.argv[2], size=(px, px))
                time.sleep(0.02)
        elif action == "clear":
            clear(dev)
            flush(dev)
        elif action == "image":
            # argv[2] is the reading-order position (1 = top-left).
            # Add "hw" as a 4th arg to send the raw hardware number instead.
            n = int(sys.argv[2])
            raw_hw = len(sys.argv) > 4 and sys.argv[4] == "hw"
            set_image(dev, n if raw_hw else pos_to_hw(n), sys.argv[3])
        else:
            sys.exit(f"Unknown action: {action}")
        time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        dev.close()


if __name__ == "__main__":
    main()
