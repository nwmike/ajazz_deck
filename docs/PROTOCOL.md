# Ajazz AKP153E: protocol and hardware notes

Measured on one unit: label "AJAZZ × NACODEX AKP153E 白色 国际版 (White)",
S/N prefix `ARXAKP153EW2506…`, tested from macOS with `hidapi`. Everything here was
confirmed on that device unless marked *unverified*. `tools/ajazz_probe.py` reproduces
each measurement.

## USB

| | |
|---|---|
| Vendor:Product | `0x0300:0x3010` |
| Strings | manufacturer/product `HOTSPOTEKUSB` / `HOTSPOTEKUSB HID DEMO` (HotSpot = Mirabox's maker) |
| HID interfaces | 3 entries (see below) |
| Driver needed | none, plain HID |

```
0300:3010 usage_page=0001 usage=0006 iface=1   keyboard; macOS won't let us open it
0300:3010 usage_page=ffa0 usage=0001 iface=0   USE THIS ONE: commands out, key events in
0300:3010 usage_page=ffa0 usage=0002 iface=0   failed to open on macOS; not needed
```

macOS gotcha: on Apple silicon the deck did not appear at all until
**System Settings → Privacy & Security → Allow accessories to connect** let it in.

## Packets

- Every output report is **1024 bytes** after a leading report-ID byte `0x00`, zero-padded.
- 512-byte packets work for short commands (brightness, clear) but **images fail
  silently** (keys stay blank). The original AKP153 uses 512; the E needs 1024.
- hidapi's `write` returns **-1** on failure instead of raising. Check it: a lost image packet
  may leave the deck out of step (suspected cause of a blank deck, *unverified*).
- Commands start with `CRT\x00\x00` followed by a 3-letter opcode.

| Command | Bytes after `CRT\x00\x00` | Notes |
|---|---|---|
| Wake / take over | `DIS` | sent once after opening |
| Brightness | `LIG\x00\x00` + 1 byte (0–100) | confirmed |
| Clear | `CLE\x00\x00\x00` + key (`0xFF` = all) | confirmed |
| Image header | `BAT` + 4-byte big-endian JPEG length + 1-byte target index | then the JPEG in 1024-byte chunks |
| Commit | `STP` | flush pending image updates to the screens |
| Heartbeat | `CONNECT` | sent every 10 s; carried over from AKP153 lore, *unverified* whether the E needs it |

When no host software is connected, the deck shows a built-in Ajazz logo.

## Key events (input)

Read 1024 bytes from the `ffa0/0001` interface:

```
41 43 4b 00 00 4f 4b 00 00 KK SS ...   "ACK\0\0OK\0\0" + key + state
KK = hardware key number (1..15)   SS = 1 down, 0 up
```

## Key numbering

Hardware numbers run **down the columns starting at the top-right**:

```
13  10   7   4   1
14  11   8   5   2      side
15  12   9   6   3      strip
```

Reading-order position `p` (1 = top-left) → hardware number:
`row, col = divmod(p - 1, 5); hw = (4 - col) * 3 + row + 1`.
The same numbers address both images and key events.

## Images

- **Format:** baseline JPEG (quality 90 works), RGB.
- **Size limit:** keep each JPEG under about **10 KB**. A 10,367-byte side strip had its last
  16-pixel block row garbled from roughly byte 10,000 on (upright: a band at the lower left).
  Capping the size fixed it on a real deck. The exact limit is *unverified*; the driver stays under 9 KB by lowering the quality.
- **Rotation:** the panel shows images rotated a quarter turn, so pre-rotate **90° CCW**
  (`PIL: img.rotate(90, expand=True)`). No mirroring.
- **Key size:** **100×100** fills a key window edge to edge (found by stepping 85→120 on
  the center key; 85 left a margin, the size the original AKP153 code used).
- **Anchoring and overflow:** the keys and side strip behave like one framebuffer behind
  the white cover. Images larger than a window are *not* clipped to it; they bleed into
  neighbouring windows. Oversized images appear anchored at their top-right (in upright
  orientation). Keep images at the measured sizes.

### Side strip

- Indices **16, 17, 18** each address a section, top to bottom. With square 85 px
  tiles, gaps showed between them.
- Simpler and gap-free: send **one tall image to index 16**, **80 px wide × up to ~370 px
  tall** (360 used by default). Measured with a labeled ruler: width ≈ 80, usable height
  ≈ 370 from where index 16 starts.
- A **~20 px band at the very top** of the strip is not reachable from index 16. Index
  0 and 19–24, 64 and 128 showed nothing.
- **Don't exceed ~370 tall:** an 80×420 image overflowed and blanked/corrupted the
  bottom-right keys.

## Not yet known

- Whether the side strip is touch-sensitive or can be pressed (no events seen so far,
  not exhaustively tested).
- Maximum refresh rate (matters for animation). A timing test is on the roadmap.
- Exact gap between key windows behind the cover (matters for full-deck artwork that spans
  keys).
- Whether a brightness command persists across power cycles.
- Behaviour on Windows / Linux hidapi backends (report ID handling, interface selection).
