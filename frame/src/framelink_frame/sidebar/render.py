"""Einstieg: Registry-Einträge -> fertige RGBA-Leiste, zwischengespeichert."""
import hashlib
import json
from collections import OrderedDict
from datetime import date

from math import ceil

from PIL import Image

from .. import i18n
from . import fonts
from .data import build_data
from .layout import build_layout, tab_cell
from .paint import paint
from .paint import text as text_
from .theme import THEMES

_CACHE: OrderedDict = OrderedDict()
_MAX = 4


def _get(entries, today, size, style, horizon, multi_line, rows, weather, show_time, countdown, pad=None, base=None):
    digest = hashlib.sha1(json.dumps([entries, weather], sort_keys=True, default=str).encode()).hexdigest()
    key = (i18n._lang, today, digest, style, horizon, bool(multi_line), tuple(size), rows, bool(show_time), bool(countdown), pad, base)
    hit = _CACHE.get(key)
    if hit is None:
        layout = build_layout(build_data(entries, today, (weather or {}).get("days")), tuple(size), horizon,
                              multi_line, rows, bool(show_time), bool(countdown), pad, base)
        hit = (paint(layout, THEMES[style]), layout)
        _CACHE[key] = hit
        while len(_CACHE) > _MAX:
            _CACHE.popitem(last=False)
    else:
        _CACHE.move_to_end(key)
    return hit


def render_sidebar(entries: list, today: date, size: tuple, *, style: str = "dark", horizon: int = 4,
                   multi_line: bool = True, rows: str = "zebra", weather: dict | None = None, show_time: bool = False,
                   countdown: bool = False, pad: float | None = None, base: float | None = None):
    """Leiste in `size` (Breite = 25 % des Bildschirms) als RGBA. Das Ergebnis wird gecacht; nicht verändern, nur kopieren.
    `weather` ist der Block "weather" aus calendar.json; mit `show_time` bleibt in der Heute-Zeile Platz für die Uhrzeit."""
    return _get(entries, today, size, style, horizon, multi_line, rows, weather, show_time, countdown, pad, base)[0]


def time_spot(entries: list, today: date, size: tuple, *, style: str = "dark", horizon: int = 4,
              multi_line: bool = True, rows: str = "zebra", weather: dict | None = None, countdown: bool = False,
              pad: float | None = None, base: float | None = None) -> tuple | None:
    """Wo die Uhr in der Heute-Zeile steht: (x, Mitte y, Breite, Schriftgröße). None, wenn es keinen Platz dafür gibt.
    Braucht das Layout der ganzen Leiste, also einmal je Bild ermitteln und dann nur noch `time_image` aufrufen."""
    layout = _get(entries, today, size, style, horizon, multi_line, rows, weather, True, countdown, pad, base)[1]
    s = layout.status
    if s is None or s.time_icon_x is None:
        return None
    return s.time_x, s.cy, s.time_w, s.time_px


def time_image(text: str, spot: tuple, style: str = "dark"):
    """Die Uhrzeit für diesen Platz: (RGBA-Kachel, (x, y)) in Leistenkoordinaten. Die Kachel enthält nur die Ziffern."""
    x0, cy, width, px = spot
    f = fonts.get("grotesk", 600, px)
    cell = tab_cell(f)
    top = cy - px * 1.1 / 2
    base = fonts.baseline(f, top, 1.1 * px)
    w, h = ceil(width) + 4, ceil(1.1 * px) + 6
    tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 2.0
    for ch in text:
        cw = cell if ch.isdigit() else f.getlength(ch)
        text_(tile, x + (cw - f.getlength(ch)) / 2, base - top + 2, ch, f, THEMES[style].fg)
        x += cw
    return tile, (round(x0) - 2, round(top) - 2)


def time_tile(text: str, entries: list, today: date, size: tuple, *, style: str = "dark", **layout):
    """`time_spot` und `time_image` in einem; None ohne Platz für die Uhr."""
    spot = time_spot(entries, today, size, style=style, **layout)
    return None if spot is None else time_image(text, spot, style)
