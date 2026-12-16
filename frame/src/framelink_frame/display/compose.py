"""
Slot composition for the calendar layout: photo area (left 75 % of the screen), a
feathered or mirrored edge toward the free space, and the calendar sidebar (right 25 %).

Sizes follow the design spec: u = screen width / 100 pixels. All blurring is done at
1/8 resolution and scaled up, which is far cheaper on the Pi and looks just as soft.
"""
from __future__ import annotations

import functools
from datetime import date
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from .. import i18n
from ..sidebar import render_sidebar
from ..sidebar.layout import PAD_U
from . import renderer
from ..sidebar.theme import THEMES
from .footer import CARD_FOOT_U, FOOT_H_U, FREE_MIN_U, render_footer

PANE_FRACTION = 0.75
PAIR_GAP = 0.005            # gap between the two photos of a pair, as a share of the group width
BG_BLUR_U = 3.0             # background blur sigma (u)
BG_BRIGHTNESS = 0.7
MIRROR_BLUR_U = 2.0
MIRROR_BRIGHTNESS = 0.75
GLASS_BLUR_U = 1.8
GLASS_SATURATION = 1.3
EDGE_FEATHER_U = {"hard": 0.0, "soft": 6.0, "softer": 10.0, "mirror": 3.0, "card": 0.0}
CARD_RADIUS_U = 1.0
SIDE_GROW_U = 6.0           # "card" edge: the sidebar takes the width the photo leaves over, at most this much (u)
FREE_TOLERANCE = 0.995      # a photo narrower/shorter than this share of the pane leaves free space
_DIV = 8                    # blur resolution divisor


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------

def plan_layout(aspects: list[float], pane_w: int, pane_h: int) -> list[tuple[int, int, int, int]]:
    """
    Rectangles (x, y, w, h) in pane coordinates. All photos share one height; the group
    (two photos get a 1.2 % gap) is fitted into the pane without cropping and centred.
    """
    n = len(aspects)
    gap_ratio = PAIR_GAP if n == 2 else 0.0
    group_aspect = sum(aspects) / (1 - gap_ratio)
    if group_aspect >= pane_w / pane_h:
        gw, gh = pane_w, round(pane_w / group_aspect)
    else:
        gw, gh = round(pane_h * group_aspect), pane_h
    gap = round(gw * gap_ratio)
    photos_w = gw - gap * (n - 1)
    widths = [round(photos_w * a / sum(aspects)) for a in aspects]
    widths[-1] = photos_w - sum(widths[:-1])        # absorb rounding in the last photo
    x, y = (pane_w - gw) // 2, (pane_h - gh) // 2
    rects = []
    for w in widths:
        rects.append((x, y, w, gh))
        x += w + gap
    return rects


def group_box(rects: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    return x0, y0, max(r[0] + r[2] for r in rects) - x0, max(r[1] + r[3] for r in rects) - y0


def free_axes(box: tuple[int, int, int, int], pane_w: int, pane_h: int) -> tuple[bool, bool]:
    """(horizontal, vertical): does the photo group leave free space on that axis?"""
    return box[2] < pane_w * FREE_TOLERANCE, box[3] < pane_h * FREE_TOLERANCE


# ---------------------------------------------------------------------------
# Masks (smoothstep ramps)
# ---------------------------------------------------------------------------

def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def _ramp(n: int, r: int) -> bytes:
    """n values 0..255: smoothstep up over r px at the start and down over r px at the end."""
    r = min(r, n // 2)
    vals = bytearray([255]) * n
    for i in range(r):
        a = round(255 * _smooth((i + 0.5) / r))
        vals[i] = a
        vals[n - 1 - i] = a
    return bytes(vals)


@functools.lru_cache(maxsize=8)
def feather_mask(w: int, h: int, rx: int, ry: int, fade_bottom: bool = True, fade_top: bool = True) -> Image.Image:
    """L mask for a w x h photo group: 0 at the border, 255 inside, ramp widths rx / ry (0 = hard). Do not modify."""
    white = Image.new("L", (w, h), 255)
    mx = Image.frombytes("L", (w, 1), _ramp(w, rx)).resize((w, h), Image.NEAREST) if rx else white
    ramp = bytearray(_ramp(h, ry)) if ry else bytearray()
    if ry and not fade_bottom:
        r = min(ry, h // 2)
        ramp[h - r:] = b"\xff" * r
    if ry and not fade_top:
        r = min(ry, h // 2)
        ramp[:r] = b"\xff" * r
    my = Image.frombytes("L", (1, h), bytes(ramp)).resize((w, h), Image.NEAREST) if ry else white
    return ImageChops.multiply(mx, my)


def _fade(size: tuple[int, int], side: str) -> Image.Image:
    """Mask for a mirrored copy on `side` ('l','r','t','b'): opaque at the photo, transparent far away."""
    w, h = size
    n = w if side in "lr" else h
    vals = bytearray(n)
    for i in range(n):
        near_first = side in "rb"                       # copy to the right/below: photo edge is at index 0
        dist = ((i if near_first else n - 1 - i) + 0.5) / n
        vals[i] = round(255 * (1 - _smooth(dist)))
    shape = (n, 1) if side in "lr" else (1, n)
    return Image.frombytes("L", shape, bytes(vals)).resize((w, h), Image.NEAREST)


# ---------------------------------------------------------------------------
# Background and edge
# ---------------------------------------------------------------------------

def background(photos: list[Image.Image], w: int, h: int, u: float) -> Image.Image:
    """Blurred, darkened cover of the photo(s). A pair crossfades photo 1 (left) into photo 2 (right)."""
    sw, sh = max(1, w // _DIV), max(1, h // _DIV)

    def one(p: Image.Image) -> Image.Image:
        s = max(sw / p.width, sh / p.height) * 1.15      # slightly oversized so the blur has no dark rim
        sm = p.resize((max(sw, round(p.width * s)), max(sh, round(p.height * s))), Image.BILINEAR, reducing_gap=2.0)
        l, t = (sm.width - sw) // 2, (sm.height - sh) // 2
        return sm.crop((l, t, l + sw, t + sh)).filter(ImageFilter.GaussianBlur(BG_BLUR_U * u / _DIV))

    smalls = [one(p) for p in photos]
    small = smalls[0]
    if len(smalls) == 2:
        small = renderer._crossfade(smalls[0], smalls[1], sw, sh, sw // 2, max(2, int(sw * 0.2)))
    return ImageEnhance.Brightness(small.resize((w, h), Image.BICUBIC)).enhance(BG_BRIGHTNESS)


def mirror_layer(group: Image.Image, origin: tuple[int, int], pane: tuple[int, int],
                 free: tuple[bool, bool], u: float, overlap: int = 0) -> Image.Image:
    """
    RGBA layer (pane size): blurred mirror images of the photo group on the free sides, fading outward.
    The copies reach `overlap` px under the photo, so the feathered photo edge blends into the mirror
    (not into the plain background, which would leave a dark seam).
    """
    pw, ph = pane
    q = lambda v: max(1, round(v / _DIV))                                    # noqa: E731
    gs = group.convert("RGB").resize((q(group.width), q(group.height)), Image.BILINEAR)
    layer = Image.new("RGBA", (q(pw), q(ph)), (0, 0, 0, 0))
    blur = ImageFilter.GaussianBlur(MIRROR_BLUR_U * u / _DIV)
    x, y = round(origin[0] / _DIV), round(origin[1] / _DIV)      # positions may be 0 (q() would bump them to 1)
    ov = round(overlap / _DIV)
    sides = (["l", "r"] if free[0] else []) + (["t", "b"] if free[1] else [])
    for side in sides:
        m = ImageOps.mirror(gs) if side in "lr" else ImageOps.flip(gs)
        m = ImageEnhance.Brightness(m.filter(blur)).enhance(MIRROR_BRIGHTNESS)
        pos = {"l": (x - m.width + ov, y), "r": (x + gs.width - ov, y),
               "t": (x, y - m.height + ov), "b": (x, y + gs.height - ov)}[side]
        layer.paste(m.convert("RGBA"), pos, _fade(m.size, side))
    return layer.resize((pw, ph), Image.BICUBIC)


def glass_backdrop(bg_region: Image.Image, u: float) -> Image.Image:
    """What shows through the glass sidebar: the background, softened further and more saturated."""
    sw, sh = max(1, bg_region.width // _DIV), max(1, bg_region.height // _DIV)
    small = bg_region.resize((sw, sh), Image.BILINEAR).filter(ImageFilter.GaussianBlur(GLASS_BLUR_U * u / _DIV))
    return ImageEnhance.Color(small.resize(bg_region.size, Image.BICUBIC)).enhance(GLASS_SATURATION)


# ---------------------------------------------------------------------------
# Whole slot
# ---------------------------------------------------------------------------

def bands(aspects: list[float], pane_w: int, sh: int, u: float, free_min_u: float = FREE_MIN_U,
          foot_u: float = FOOT_H_U) -> tuple[int, int, int]:
    """(photo height, free band, info band) in px for a slot with an info line.

    The free band (on the side away from the info line) starts at a thin margin and the info band at its minimum
    height. Space the photo format leaves over goes to the free band first, until both are equally high, then to both."""
    m, f = round(free_min_u * u), round(foot_u * u)
    gh = group_box(plan_layout(aspects, pane_w, sh - m - f))[3]
    slack = sh - m - f - gh
    if slack <= f - m:
        return gh, m + slack, f
    rest = slack - (f - m)
    return gh, f + rest // 2, f + rest - rest // 2


def pane_width(aspects: list[float], size: tuple[int, int], cal, has_info: bool) -> int:
    """Width of the photo area. Normally 75 % of the screen; with the "card" edge the sidebar grows into the width the
    photos leave over (up to SIDE_GROW_U), so there is no odd gap between photo and calendar."""
    sw, sh = size
    u = sw / 100
    pane_w = round(sw * PANE_FRACTION)
    if cal.edge != "card":
        return pane_w
    mg = sidebar_pad(size, cal)
    if has_info:
        _, free_h, foot_h = bands(aspects, pane_w - mg, sh, u, PAD_U, CARD_FOOT_U)
        avail_h = sh - free_h - foot_h
    else:
        avail_h = sh - 2 * mg
    gw = group_box(plan_layout(aspects, pane_w - mg, avail_h))[2]
    return pane_w - min(pane_w - mg - gw, round(SIDE_GROW_U * u))


def sidebar_pad(size: tuple[int, int], cal) -> int | None:
    """Spacing (px) around the sidebar content in the card layout; None = the sidebar's own default."""
    return round(PAD_U * size[0] / 100) if cal.edge == "card" else None


def sidebar_base(size: tuple[int, int], cal) -> int | None:
    """Width (px) that sets the sidebar's type size in the card layout: the normal quarter of the screen. A wider
    sidebar (the photo left room) keeps the same type and rows and just has more room for the text."""
    return size[0] - round(size[0] * PANE_FRACTION) if cal.edge == "card" else None


def foot_height(aspects: list[float], pane_w: int, sh: int, u: float) -> int:
    return bands(aspects, pane_w, sh, u)[2]


def _round_corners(group: Image.Image, rects, origin, radius: int) -> None:
    """Rounded corners for every photo of the group (alpha of `group`), smoothed by supersampling."""
    gx, gy = origin
    k = 4
    alpha = Image.new("L", (group.width * k, group.height * k), 0)
    draw = ImageDraw.Draw(alpha)
    for x, y, w, h in rects:
        draw.rounded_rectangle(((x - gx) * k, (y - gy) * k, (x - gx + w) * k - 1, (y - gy + h) * k - 1), radius * k, fill=255)
    group.putalpha(ImageChops.multiply(group.getchannel("A"), alpha.resize(group.size, Image.LANCZOS)))


def _card_shadow(full: Image.Image, rects, radius: int, u: float) -> None:
    """Soft shadow under the photos, drawn over the whole screen so the sidebar edge does not cut it off.
    Done at 1/4 size: a shadow is smooth anyway."""
    k = 4
    small = Image.new("L", (full.width // k, full.height // k), 0)
    draw, dy = ImageDraw.Draw(small), round(0.3 * u)
    for x, y, w, h in rects:
        draw.rounded_rectangle(((x) // k, (y + dy) // k, (x + w - 1) // k, (y + h - 1 + dy) // k), radius // k, fill=90)
    shadow = small.filter(ImageFilter.GaussianBlur(0.5 * u / k)).resize(full.size, Image.BILINEAR)
    full.paste((0, 0, 0), None, shadow)


def _aspect(path: Path) -> float:
    with Image.open(path) as im:
        return im.width / im.height


def _layout(aspects: list[float], size: tuple[int, int], cal, has_info: bool, info_top: bool) -> tuple[list, int, int]:
    """(photo rects, width of the photo area, height of the info strip) of a calendar slot."""
    sw, sh = size
    u = sw / 100
    pane_w = pane_width(aspects, size, cal, has_info)
    card = cal.edge == "card"
    mg = sidebar_pad(size, cal) or 0                    # card: the one spacing, on the left, top and bottom; on the right the sidebar has it
    if not has_info:
        return [(x + mg, y + mg, w, h) for x, y, w, h in plan_layout(aspects, pane_w - mg, sh - 2 * mg)], pane_w, 0
    _, free_h, foot_h = (bands(aspects, pane_w - mg, sh, u, PAD_U, CARD_FOOT_U) if card
                         else bands(aspects, pane_w - mg, sh, u))
    top = foot_h if info_top else free_h                # where the photos start
    planned = plan_layout(aspects, pane_w - mg, sh - free_h - foot_h)
    return [(x + mg, top, w, h) for x, _, w, h in planned], pane_w, foot_h


def photo_rects(paths: list[Path], size: tuple[int, int], cal, has_info: bool, info_top: bool = False) -> tuple[list, int]:
    """Where compose_slot puts the photos, and their corner radius; effects use it to lie on the edges."""
    rects, _, _ = _layout([_aspect(p) for p in paths], size, cal, has_info, info_top)
    return rects, round(CARD_RADIUS_U * size[0] / 100) if cal.edge == "card" else 0


def compose_slot(paths: list[Path], size: tuple[int, int], cal, entries: list, today: date,
                 weather: dict | None = None, show_time: bool = False, info: tuple | None = None,
                 info_top: bool = False, note: str | None = None) -> Image.Image:
    """
    Render a photo slot (one photo or a portrait pair) plus the calendar sidebar.
    `cal` is the CalendarConfig; `entries` the registry entries from calendar.json.
    `info` = (left parts, right parts) of the info line: it gets its own strip under the photos, the same
    for every photo format, at the bottom or (`info_top`) at the top. None = no info line (overlay off).
    `note` goes in the middle of the info line (years married).
    """
    sw, sh = size
    u = sw / 100
    i18n.set_language(cal.language)
    aspects = [_aspect(p) for p in paths]
    rects, pane_w, foot_h = _layout(aspects, size, cal, info is not None, info_top)
    side_w = sw - pane_w

    card = cal.edge == "card"
    mg = sidebar_pad(size, cal) or 0
    area_h = sh - foot_h                                  # where a bottom info line starts
    photos = [
        renderer._load_pil(p, fit=(r[2], r[3])).resize((r[2], r[3]), Image.LANCZOS)
        for p, r in zip(paths, rects)
    ]
    gx, gy, gw, gh = group_box(rects)
    free = free_axes((gx, gy, gw, gh), pane_w, sh)

    glass = cal.style == "glass"
    # Every free area (beside / above / below the photo) looks like the sidebar and the info line: glass shows one
    # softened, saturated backdrop of the photo across the whole screen, dark and light the panel colour
    glass_full = glass_backdrop(background(photos, sw, sh, u), u) if glass else None
    canvas = (glass_full.crop((0, 0, pane_w, sh)).convert("RGBA") if glass
              else Image.new("RGBA", (pane_w, sh), THEMES[cal.style].panel))
    if glass:   # the same tint the sidebar has, so free areas, info line and sidebar are one surface
        canvas.alpha_composite(Image.new("RGBA", canvas.size, THEMES["glass"].panel))

    group = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    for photo, r in zip(photos, rects):
        group.paste(photo, (r[0] - gx, r[1] - gy))
    if card:
        _round_corners(group, rects, (gx, gy), round(CARD_RADIUS_U * u))
    fe = round(EDGE_FEATHER_U[cal.edge] * u)
    if cal.edge == "mirror" and any(free):
        canvas.alpha_composite(mirror_layer(group, (gx, gy), (pane_w, sh), free, u, fe))
    if fe and any(free):
        mask = feather_mask(gw, gh, fe if free[0] else 0, fe if free[1] else 0, fade_bottom=info is None or info_top,
                            fade_top=info is None or not info_top)
        group.putalpha(ImageChops.multiply(group.getchannel("A"), mask))
    if not card:
        canvas.alpha_composite(group, (gx, gy))

    full = Image.new("RGB", (sw, sh))
    full.paste(canvas.convert("RGB"), (0, 0))
    if glass:
        full.paste(glass_full.crop((pane_w, 0, sw, sh)), (pane_w, 0))
    side = render_sidebar(entries, today, (side_w, sh), style=cal.style, horizon=cal.horizon_weeks,
                          multi_line=cal.multi_line, weather=weather, show_time=show_time, countdown=cal.countdown,
                          pad=sidebar_pad(size, cal), base=sidebar_base(size, cal))
    if glass:   # one continuous surface: no edge line between the sidebar and the photo area
        side = side.copy()
        side.paste(Image.new("RGBA", (1, sh), THEMES["glass"].panel), (0, 0))
    full.paste(side, (pane_w, 0), side)
    if card:    # after the sidebar: the shadow reaches over the seam instead of stopping at it
        _card_shadow(full, rects, round(CARD_RADIUS_U * u), u)
        full.paste(group, (gx, gy), group)
    if info is not None:
        # card: the text spans exactly the photo edges; otherwise it keeps its own margin from the pane edges
        foot = render_footer(pane_w - mg, foot_h, u, cal.style, *info, margin_u=0, note=note) if card else render_footer(pane_w, foot_h, u, cal.style, *info, note=note)
        full.paste(foot, (mg, 0 if info_top else area_h), foot)
    return full
