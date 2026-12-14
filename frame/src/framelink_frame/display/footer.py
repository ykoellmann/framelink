"""Info line under the photos (calendar layout): place and date on the left, person (and album) on the right.

Drawn with Pillow in the calendar's style (dark / glass / light), so it reads as one piece with the sidebar.
"""
from __future__ import annotations

from PIL import Image

from ..sidebar import fonts
from ..sidebar.paint import _tx
from ..sidebar.layout import PAD_U
from ..sidebar.theme import THEMES

FOOT_H_U = 4.0      # height in u (screen width / 100): the text just fits, with a little air
FREE_MIN_U = 0.0    # thinnest free band on the side away from the info line: none, the photo may touch the edge
TEXT_U = 1.6        # font size in u
MARGIN_U = 2.0      # distance of the text from the left and right edge in u (not the card layout, see below)
INK_U = 1.5         # height of the text as the eye sees it, cap top to descender bottom, in u
CARD_FOOT_U = 2 * PAD_U + INK_U   # card layout: PAD_U above and below the text, nothing else
SEP = "  ·  "


def _fit(parts: list[str], px: float, max_w: float):
    """(primary, secondary) strings that fit max_w; the secondary part is cut first."""
    parts = [p for p in parts if p]
    if not parts:
        return "", "", 0.0
    f = fonts.get("inter", 600, px)
    head, tail = parts[0], SEP.join(parts[1:])
    hw = f.getlength(head)
    if hw > max_w or not tail:
        head, hw = fonts.ellipsize(f, head, max_w)
        return head, "", hw
    tail = SEP + tail
    tail, tw = fonts.ellipsize(fonts.get("inter", 500, px), tail, max_w - hw)
    return head, tail, hw + tw


def render_footer(w: int, h: int, u: float, style: str, left: list[str], right: list[str],
                  margin_u: float = MARGIN_U) -> Image.Image:
    """Transparent RGBA strip w x h with just the text: the panel look comes from the surface below it, which
    is the same for the info line, the free areas around the photo and the sidebar. `left` / `right` are the
    parts of each side (first one bold, the rest dimmed)."""
    t = THEMES[style]
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px, m, cy = TEXT_U * u, margin_u * u, h / 2 - 0.1 * u   # 0.1 u up: the descenders make the ink sit low in the line
    avail = w - 2 * m - 2 * u
    wl, wr = _fit(left, px, 1e9)[2], _fit(right, px, 1e9)[2]
    # A short side leaves its room to the long one; only when both are long do they share half each
    room = {"l": avail / 2, "r": avail / 2}
    if wl + wr <= avail:
        room = {"l": wl, "r": wr}
    elif wl <= avail / 2:
        room["r"] = avail - wl
    elif wr <= avail / 2:
        room["l"] = avail - wr
    for parts, side in ((left, "l"), (right, "r")):
        head, tail, tw = _fit(parts, px, room[side])
        x = m if side == "l" else w - m - tw
        _tx(img, x, cy, head, "inter", 600, px, t.fg, 1.25)
        if tail:
            _tx(img, x + fonts.get("inter", 600, px).getlength(head), cy, tail, "inter", 500, px, t.dim, 1.25)
    return img
