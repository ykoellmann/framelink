"""Santa's sleigh: crosses the top of the screen now and then (part of the snow effect)."""
from __future__ import annotations

import math
import random

from .base import load

FIRST_S = 20          # first flight after this long
EVERY_S = 240         # … then every so often
FLIGHT_S = 11         # one crossing
FRAMES = 12           # gallop frames in assets/sleigh.png, stacked
FRAME_W, FRAME_H = 480, 135


class Sleigh:
    def __init__(self, screen, width: int, u: float) -> None:
        self.screen, self.w, self.u = screen, width, u
        self.wait = FIRST_S
        self.flight: float | None = None      # 0..1 across the screen
        self.sparks: list[list[float]] = []   # [x, y, vx, vy, size, life]
        self.time = 0.0
        self._sheet = None

    def position(self) -> tuple[float, float, float]:
        """(left, top, tilt in degrees) of the team while it flies: left to right in a flat arc."""
        x = -FRAME_W * self.u + self.flight * (self.w + FRAME_W * self.u)
        y = (190 - 150 * math.sin(math.pi * self.flight) + 3 * math.sin(self.time * 2.2)) * self.u
        return x, y, -math.degrees(math.cos(math.pi * self.flight) * .07)

    def step(self, dt: float) -> None:
        self.time += dt
        if self.flight is None:
            self.wait -= dt
            if self.wait <= 0:
                self.flight = 0.0
        else:
            self.flight += dt / FLIGHT_S
            if self.flight >= 1:
                self.flight, self.wait = None, EVERY_S
            else:
                x, y, _ = self.position()
                for _ in range(2):
                    self.sparks.append([x + random.uniform(20, 60) * .75 * self.u, y + random.uniform(135, 160) * .75 * self.u,
                                        random.uniform(-70, -30) * self.u, random.uniform(8, 38) * self.u,
                                        random.uniform(3, 8) * self.u, 1.0])
        for s in self.sparks:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            s[5] -= dt / 2.4
        self.sparks = [s for s in self.sparks if s[5] > 0]

    def draw(self, dot) -> None:
        if self._sheet is None:          # loaded with the first frame, not while the sleigh is about to fly
            self._sheet = self.screen.upload(load("sleigh.png"))
        for n, (x, y, _, _, size, life) in enumerate(self.sparks):
            dot.color = (255, 233, 168)
            dot.alpha = int(255 * life * (.55 + .45 * math.sin(self.time * 14 + n)))
            dot.draw(dstrect=(round(x), round(y), max(1, round(size * life)), max(1, round(size * life))))
        dot.color = (255, 255, 255)
        if self.flight is None:
            return
        x, y, tilt = self.position()
        frame = int(self.time * 9 / (2 * math.pi) * FRAMES) % FRAMES
        self._sheet.draw(srcrect=(0, frame * FRAME_H, FRAME_W, FRAME_H),
                         dstrect=(round(x), round(y), round(FRAME_W * self.u), round(FRAME_H * self.u)), angle=tilt)
