"""
Fade and cut transitions between two pygame Surfaces.
"""
from __future__ import annotations

import time


def fade(screen, surface_from, surface_to, duration_ms: int = 1000, area_w: int | None = None) -> None:
    """
    Cross-fade from surface_from to surface_to over duration_ms milliseconds. Blocks the caller.

    Timed by the clock: a slow Pi shows fewer frames instead of a longer fade.
    area_w: only the first area_w pixels (the photo) are blended, the rest (calendar sidebar) switches at once.
    """
    import pygame

    w, h = screen.get_size()
    photo = pygame.Rect(0, 0, area_w or w, h)
    rest = pygame.Rect(photo.w, 0, w - photo.w, h)

    start = time.monotonic()
    while (t := (time.monotonic() - start) * 1000 / max(1, duration_ms)) < 1:
        if rest.w:   # every frame: the display flips between two buffers
            surface_to.set_alpha(None)
            screen.blit(surface_to, rest.topleft, rest)
        surface_to.set_alpha(int(255 * t))
        screen.blit(surface_from, photo.topleft, photo)
        screen.blit(surface_to, photo.topleft, photo)
        pygame.display.flip()

    surface_to.set_alpha(None)
    cut(screen, surface_to)


def cut(screen, surface_to) -> None:
    """Instant switch to surface_to."""
    import pygame
    screen.blit(surface_to, (0, 0))
    pygame.display.flip()
