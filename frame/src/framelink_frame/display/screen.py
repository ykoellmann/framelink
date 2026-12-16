"""
The window, drawn by the graphics chip (SDL renderer). Pictures are composed in ordinary pygame surfaces and
uploaded as textures; blending them is then almost free for the CPU, also on a Pi Zero 2W.
"""
from __future__ import annotations

import time

FPS = 30              # while an effect is moving
STRIP = 90            # rows of a full picture uploaded between two frames of an effect


class Screen:
    def __init__(self, windowed: bool) -> None:
        import pygame
        # shortcut: pygame's not yet stable renderer API, check it when upgrading pygame
        from pygame._sdl2 import video

        self._pg, self._video = pygame, video
        size = (1280, 720) if windowed else pygame.display.get_desktop_sizes()[0]
        self.window = video.Window("Framelink", size=size, fullscreen_desktop=not windowed, resizable=windowed)
        self.renderer = video.Renderer(self.window)
        self.base = None        # the picture shown, kept to redraw under a moving effect
        self.effect = None      # see effects/; drawn on top of every frame
        self._stepped = 0.0
        self._due = 0.0         # when the next effect frame is due

    @property
    def size(self) -> tuple[int, int]:
        return tuple(self.window.size)

    def upload(self, surface):
        """A texture of the surface; its `alpha` (0-255) blends it over what is already drawn."""
        width, height = surface.get_size()
        if self.effect and self.base and (width, height) == self.size:
            # A whole picture takes a tenth of a second: hand it over in strips and keep the effect moving
            texture = self._video.Texture(self.renderer, (width, height))
            for y in range(0, height, STRIP):
                area = (0, y, width, min(STRIP, height - y))
                texture.update(surface.subsurface(area), area)
                self.refresh()
        else:
            texture = self._video.Texture.from_surface(self.renderer, surface)
        texture.blend_mode = self._pg.BLENDMODE_BLEND
        return texture

    def update(self, surface, rect) -> None:
        """Only `rect` of the shown picture changed (the clock): upload just that."""
        if self.base:
            self.base.update(surface.subsurface(rect), rect)
            self.refresh()

    def present(self) -> None:
        if self.effect:
            now = time.monotonic()
            self.effect.step(min(.1, now - self._stepped))
            self._stepped = now
            self.effect.draw()
        self.renderer.present()

    def refresh(self) -> None:
        """Next frame over the unchanged picture; with an effect, at an even pace."""
        if self.base:
            if self.effect:
                time.sleep(max(0.0, self._due - time.monotonic()))
                self._due = max(self._due + 1 / FPS, time.monotonic())
            self.base.draw()
            self.present()

    def close(self) -> None:
        """Release textures and the renderer before pygame quits: freed afterwards they crash the process."""
        import gc
        self.effect = self.base = None
        gc.collect()
        self.renderer = None
        self.window.destroy()

    def black(self) -> None:
        self.base = None
        self.renderer.draw_color = (0, 0, 0, 255)
        self.renderer.clear()
        self.renderer.present()
