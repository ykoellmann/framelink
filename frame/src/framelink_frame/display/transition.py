"""
Fade and cut transitions between two pygame Surfaces on a `screen.Screen`.
"""
from __future__ import annotations

import time


def fade(screen, surface_from, surface_to, duration_ms: int = 1000, area_w: int | None = None) -> None:
    """
    Cross-fade from surface_from to surface_to over duration_ms milliseconds. Blocks the caller.

    Timed by the clock: a slow Pi shows fewer frames instead of a longer fade.
    area_w: only the first area_w pixels (the photo) are blended, the rest (calendar sidebar) switches at once.
    """
    w, h = surface_to.get_size()
    photo = (0, 0, area_w or w, h)
    rest = (photo[2], 0, w - photo[2], h)
    # surface_from is what the screen shows, so its texture is usually there already
    old, new = screen.base or screen.upload(surface_from), screen.upload(surface_to)

    old.alpha = 255
    start = time.monotonic()
    while (t := (time.monotonic() - start) * 1000 / max(1, duration_ms)) < 1:
        old.draw(srcrect=photo, dstrect=photo)
        new.alpha = int(255 * t)
        new.draw(srcrect=photo, dstrect=photo)
        if rest[2]:
            new.alpha = 255
            new.draw(srcrect=rest, dstrect=rest)
        screen.present()

    new.alpha = 255
    screen.base = new
    new.draw()
    screen.present()


def cut(screen, surface_to) -> None:
    """Instant switch to surface_to."""
    screen.base = screen.upload(surface_to)
    screen.base.draw()
    screen.present()
