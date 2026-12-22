"""Images sent to the deck must stay under its size limit, or their end is garbled."""
import io
import os

import pytest
from PIL import Image
from ajazz_deck import device


def noise(size):
    return Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))   # worst case for JPEG


@pytest.mark.parametrize("size", [(100, 100), (360, 80), (370, 80)])
def test_jpeg_fits_the_deck(size):
    data = device.encode_jpeg(noise(size))
    assert len(data) <= device.MAX_JPEG
    assert Image.open(io.BytesIO(data)).size == size


def test_simple_image_keeps_full_quality():
    img, buf = Image.new("RGB", (100, 100), "#22d3ee"), io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    assert device.encode_jpeg(img) == buf.getvalue()
