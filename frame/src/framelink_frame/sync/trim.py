"""Turn a downloaded photo upright and cut black bars that are part of it (screenshots, letterboxing, scans)."""
from __future__ import annotations

import math
import os
from pathlib import Path

from PIL import Image, ImageOps

_BLACK = 12        # up to this brightness a pixel counts as black
_NOISE = 0.01      # a row or column with a smaller share of lighter pixels still is a bar
_MIN_BAR = 0.008   # thinner bars are not worth re-encoding the photo
_MIN_KEEP = 0.3    # never cut away more than this much: a dark photo is not a bar
_STRIP = 0.03      # a thin strip at the very edge with little in it (home indicator) is part of a bar
_SCAN = 320        # the bars are looked for in a picture this big, the cut is made on the real one


def _bar(profile: list[int]) -> int:
    """How many rows (or columns) at the start of this profile of lighter-pixel shares belong to a black bar."""
    n = len(profile)

    def skip(i: int, limit: float) -> int:
        while i < n and profile[i] <= limit:
            i += 1
        return i

    need = math.ceil(n * _MIN_BAR)
    best = 0
    for strip in range(min(math.ceil(n * _STRIP), n) + 1):   # 0 = plain bar; more = sparse rows at the edge first
        if strip and profile[strip - 1] > 255 * 0.5:
            break
        end = skip(strip, 255 * _NOISE)
        if end - strip >= need:
            best = max(best, end)
    return best


def content_box(im: Image.Image) -> tuple[float, float, float, float] | None:
    """(left, top, right, bottom) of the photo without its black bars, as shares of its size 0..1;
    None if there is nothing to cut."""
    small = im.convert("L")
    small.thumbnail((_SCAN, _SCAN))
    w, h = small.size
    lit = small.point(lambda p: 255 if p > _BLACK else 0)
    cols = list(lit.resize((w, 1), Image.BOX).getdata())   # per column: share of lighter pixels
    rows = list(lit.resize((1, h), Image.BOX).getdata())
    left, right, top, bottom = _bar(cols), _bar(cols[::-1]), _bar(rows), _bar(rows[::-1])
    if not (left or right or top or bottom):
        return None
    if w - left - right < w * _MIN_KEEP or h - top - bottom < h * _MIN_KEEP:
        return None
    # one pixel of the scan further in wherever a bar was found: the edge of a bar is blurred
    left, right, top, bottom = (b + (b > 0) for b in (left, right, top, bottom))
    return left / w, top / h, 1 - right / w, 1 - bottom / h


def trim_black_bars(path: Path) -> bool:
    """Apply the EXIF rotation and cut the black bars off a cached JPEG in place. True if the file was changed.
    The display ignores EXIF, so the pixels themselves have to be upright."""
    with Image.open(path) as im:
        if im.format != "JPEG":
            return False
        turned = im.getexif().get(0x0112, 1) != 1
        im.draft("L", (_SCAN * 2, _SCAN * 2))   # decode small: only the bars are searched for here
        box = content_box(ImageOps.exif_transpose(im))
    if box is None and not turned:
        return False
    with Image.open(path) as full:
        icc = full.info.get("icc_profile")
        cut = ImageOps.exif_transpose(full)
        if box:
            w, h = cut.size
            cut = cut.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h)))
        tmp = path.with_suffix(".tmp")
        cut.save(tmp, "JPEG", quality=92, icc_profile=icc)
    os.replace(tmp, path)
    return True
