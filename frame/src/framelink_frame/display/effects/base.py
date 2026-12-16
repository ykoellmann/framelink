"""What all effects share: the screen, the photos they can lie on, and the picture changes."""
from __future__ import annotations

from pathlib import Path

ASSETS = Path(__file__).parent / "assets"


def load(name: str):
    """A graphic from assets/ as a pygame surface."""
    import pygame

    return pygame.image.load(str(ASSETS / name))


class Effect:
    """Sizes are px on a 1920 px wide screen, scaled by `u`."""

    def __init__(self, screen, size: tuple[int, int] | None = None) -> None:
        self.screen = screen
        self.w, self.h = size or screen.size
        self.u = self.w / 1920
        self.time = 0.0
        self.key, self.rects = None, []

    def set_scene(self, key, rects: list, radius: int) -> None:
        """The picture now shown: `key` names the photos, `rects` are their (x, y, w, h)."""
        if key == self.key and list(rects) == self.rects:
            return
        self.key, self.rects = key, list(rects)
        self.changed(radius)

    def changed(self, radius: int) -> None:
        """A new picture: let go of what lay on the old photos."""

    def step(self, dt: float) -> None:
        self.time += dt

    def draw(self) -> None:
        raise NotImplementedError
