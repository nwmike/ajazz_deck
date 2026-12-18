"""Key numbering: reading-order positions vs. the hardware numbers in docs/PROTOCOL.md."""

from ajazz_deck import device

# The layout measured on the device (PROTOCOL.md, "Key numbering"), in reading order.
MEASURED = [
    13, 10, 7, 4, 1,
    14, 11, 8, 5, 2,
    15, 12, 9, 6, 3,
]


def test_pos_to_hw_matches_measured_layout():
    assert [device.pos_to_hw(p) for p in range(1, 16)] == MEASURED


def test_hw_to_pos_round_trip():
    assert sorted(device.HW_TO_POS) == list(range(1, 16))
    for pos in range(1, 16):
        assert device.HW_TO_POS[device.pos_to_hw(pos)] == pos
