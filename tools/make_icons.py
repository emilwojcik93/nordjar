"""makes assets-films/*.png, the icons of Rulla: a rounded square with a play triangle and a rolling wheel below it. python3 tools/make_icons.py
Nothing but Python. SPDX-License-Identifier: GPL-3.0-or-later"""
import os
import struct
import zlib

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets-films")
SIZES = {"app_pane.png": 84, "icon.png": 84, "mini.png": 80, "tile_icon.png": 176}
RED, WHITE = (190, 30, 60), (255, 255, 255)


def colour(x, y):
    """of the point x, y in a square of 1 x 1; None: nothing"""
    dx, dy = max(abs(x - .5) - .28, 0), max(abs(y - .5) - .28, 0)
    if dx * dx + dy * dy > .2 * .2: return None
    if .36 <= x <= .72 and abs(y - .38) <= (.72 - x) * .6: return WHITE
    r = ((x - .39) ** 2 + (y - .76) ** 2) ** .5
    if .055 <= r <= .105: return WHITE                                   # the wheel
    if .55 <= x <= .76 and abs(y - .835) <= .025: return WHITE           # the way it has rolled
    return RED


def png(size, path, n=4):
    rows = b""
    for j in range(size):
        rows += b"\0"
        for i in range(size):
            got = [c for c in (colour((i + (a + .5) / n) / size, (j + (b + .5) / n) / size) for a in range(n) for b in range(n)) if c]
            rgb = [sum(c[k] for c in got) // len(got) if got else 0 for k in range(3)]
            rows += bytes(rgb + [255 * len(got) // (n * n)])
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


os.makedirs(OUT, exist_ok=True)
for name, size in SIZES.items():
    png(size, os.path.join(OUT, name))
