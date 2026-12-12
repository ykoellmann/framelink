"""Kleine Linien-Symbole für Wetter und die Heute-Zeile, mit Pillow gezeichnet.

Alle Symbole entstehen in einem 24er-Raster (Linienstärke 1,6, runde Enden, wie im Entwurf), 4x überabgetastet,
und werden als Maske geliefert. Wolken sind gefüllte Silhouetten, deren Rand durch Abtragen entsteht.
"""
from functools import lru_cache
from math import cos, pi, sin

from PIL import Image, ImageChops, ImageDraw, ImageFilter

SS = 4
STROKE = 1.6
NAMES = ("sun", "partly", "cloud", "fog", "rain", "snow", "storm", "drop", "wind", "clock")


def _canvas(px: int):
    k = px * SS / 24
    img = Image.new("L", (px * SS, px * SS), 0)
    return img, ImageDraw.Draw(img), k


def _line(d, k, pts, w=STROKE):
    r = w * k / 2
    d.line([(x * k, y * k) for x, y in pts], fill=255, width=round(w * k), joint="curve")
    for x, y in (pts[0], pts[-1]):   # runde Enden
        d.ellipse((x * k - r, y * k - r, x * k + r, y * k + r), fill=255)


def _circle(d, k, cx, cy, r, w=STROKE, fill=False):
    box = ((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k)
    d.ellipse(box, fill=255) if fill else d.ellipse(box, outline=255, width=round(w * k))


def _cloud_silhouette(px: int, dx=0.0, dy=0.0, s=1.0):
    """Gefüllte Wolke im 24er-Raster, verschoben und skaliert."""
    img, d, k = _canvas(px)
    for cx, cy, r in ((8, 14, 4), (12.5, 10.5, 5), (17, 14, 4)):
        _circle(d, k, cx * s + dx, cy * s + dy, r * s, fill=True)
    d.rectangle(((8 * s + dx) * k, (14 * s + dy) * k, (17 * s + dx) * k, (18 * s + dy) * k), fill=255)
    return img, k


def _outline(mask: Image.Image, k: float) -> Image.Image:
    """Rand einer gefüllten Form: Form minus abgetragene Form."""
    n = 2 * max(1, round(STROKE * k)) + 1
    return ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(n)))


def _cloud(px, dx=0.0, dy=0.0, s=1.0):
    sil, k = _cloud_silhouette(px, dx, dy, s)
    return _outline(sil, k), sil, k


@lru_cache(maxsize=128)
def icon_mask(name: str, px: int) -> Image.Image:
    """L-Maske des Symbols in px x px (Anti-Alias durch Verkleinern von 4x)."""
    px = max(8, int(px))
    img, d, k = _canvas(px)
    if name == "sun":
        _circle(d, k, 12, 12, 4)
        for i in range(8):
            a = i * pi / 4
            _line(d, k, [(12 + 7 * cos(a), 12 + 7 * sin(a)), (12 + 9.6 * cos(a), 12 + 9.6 * sin(a))])
    elif name == "partly":
        _circle(d, k, 9, 9, 3.2)
        for a in (180, 225, 270, 315):
            r = a * pi / 180
            _line(d, k, [(9 + 5.4 * cos(r), 9 + 5.4 * sin(r)), (9 + 7.6 * cos(r), 9 + 7.6 * sin(r))])
        out, sil, kk = _cloud(px, dx=3.5, dy=4, s=.82)
        cut = sil.filter(ImageFilter.MaxFilter(2 * round(1.6 * k) + 1))   # Luft zwischen Sonne und Wolke
        img = ImageChops.add(ImageChops.subtract(img, cut), out)
    elif name in ("cloud", "rain", "snow", "storm"):
        top = name != "cloud"
        out, _, _ = _cloud(px, dy=-2 if top else 0, s=1.0 if not top else .96)
        img = out
        d = ImageDraw.Draw(img)
        if name == "rain":
            for x in (8.5, 12.5, 16.5):
                _line(d, k, [(x, 17.5), (x - 1.2, 21)])
        elif name == "snow":
            for x, y in ((8.5, 19), (12.5, 20.5), (16.5, 19)):
                _circle(d, k, x, y, .9, fill=True)
        elif name == "storm":
            _line(d, k, [(13.5, 15.5), (10.5, 19.5), (14, 19.5), (11, 23)])
    elif name == "fog":
        for y, a, b in ((7, 5, 19), (11.5, 3, 21), (16, 6, 18), (20.5, 9, 15)):
            _line(d, k, [(a, y), (b, y)])
    elif name == "drop":
        _circle(d, k, 12, 15, 5.5, fill=True)
        d.polygon([(12 * k, 2.5 * k), (6.9 * k, 12.6 * k), (17.1 * k, 12.6 * k)], fill=255)
        img = _outline(img, k)
    elif name == "wind":
        _line(d, k, [(3, 9), (14, 9)])
        d.arc((11 * k, 3 * k, 17 * k, 9 * k), 90, 360, fill=255, width=round(STROKE * k))
        _line(d, k, [(3, 12.5), (10, 12.5)])
        _line(d, k, [(3, 16), (18, 16)])
        d.arc((15 * k, 16 * k, 21 * k, 22 * k), 270, 180, fill=255, width=round(STROKE * k))
    elif name == "clock":
        _circle(d, k, 12, 12, 9)
        _line(d, k, [(12, 7), (12, 12), (15, 14)])
    else:
        raise KeyError(name)
    return img.resize((px, px), Image.LANCZOS)
