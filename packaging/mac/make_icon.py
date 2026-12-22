"""Draw the app icon: python3 make_icon.py out.icns (macOS: uses iconutil)."""
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

COLORS = ["#22d3ee", "#818cf8", "#34d399", "#fbbf24", "#f87171", "#38bdf8", "#a78bfa", "#fb923c", "#64748b"]


def draw(n=1024):
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = n * 0.098                                   # Apple's icon grid leaves a margin
    d.rounded_rectangle((m, m, n - m, n - m), n * 0.18, fill="#0f172a")
    key, gap = n * 0.165, n * 0.04
    strip = n * 0.085
    x0 = (n - (3 * key + 3 * gap + strip)) / 2
    y0 = (n - (3 * key + 2 * gap)) / 2
    for i, c in enumerate(COLORS):
        x, y = x0 + (i % 3) * (key + gap), y0 + (i // 3) * (key + gap)
        d.rounded_rectangle((x, y, x + key, y + key), n * 0.035, fill=c)
    x = x0 + 3 * (key + gap)
    d.rounded_rectangle((x, y0, x + strip, y0 + 3 * key + 2 * gap), n * 0.03, fill="#e2e8f0")
    return img


if __name__ == "__main__":
    big = draw()
    with tempfile.TemporaryDirectory() as t:
        iset = os.path.join(t, "icon.iconset")
        os.mkdir(iset)
        for s in (16, 32, 128, 256, 512):
            big.resize((s, s), Image.LANCZOS).save(f"{iset}/icon_{s}x{s}.png")
            big.resize((2 * s, 2 * s), Image.LANCZOS).save(f"{iset}/icon_{s}x{s}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", iset, "-o", sys.argv[1]], check=True, timeout=60)
