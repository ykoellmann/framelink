"""Anniversary: rose petals tumble down and lie on the photo edges for a while, a few hearts rise."""
from __future__ import annotations

import math
import random

from .base import Effect, load

PETALS = 34
HEARTS = 4
REST_S = 20
FADE_S = 3
CELL = 128                                   # assets/petals.png: 5 cells per row, 12 petals then 3 hearts
PETAL_CELLS = (0, 1, 2, 3, 4, 5, 0, 1, 6, 7, 8, 9, 10, 11)     # mostly red, some rose and cream
HEART_CELLS = (12, 13, 14)


def cell(n: int) -> tuple[int, int, int, int]:
    return (n % 5) * CELL, n // 5 * CELL, CELL, CELL


class Petal:
    def __init__(self, width: float, height: float, u: float, anywhere: bool) -> None:
        depth = random.random()
        self.x = random.uniform(0, width)
        self.y = random.uniform(-height, 0) if anywhere else random.uniform(-160, -30) * u
        self.size = (38 + depth * 40) * u
        self.cell = random.choice(PETAL_CELLS)
        self.fall = (45 + depth * 60) * u
        self.sway = random.uniform(35, 110) * u
        self.phase, self.flip = random.uniform(0, 7), random.uniform(0, 7)
        self.flip_speed = random.uniform(1, 2.6)
        self.angle, self.spin = random.uniform(0, 7), random.uniform(-.8, .8)
        self.sticks = random.random() < .6
        self.landed, self.on_photo = 0.0, False


class Heart:
    def __init__(self, width: float, height: float, u: float, anywhere: bool) -> None:
        depth = random.random()
        self.size = (24 + depth * 34) * u
        self.cell = random.choice(HEART_CELLS)
        self.x = random.uniform(0, width)
        self.y = random.uniform(height * .4, height * 1.3) if anywhere else height + random.uniform(20, 900) * u
        self.speed = (40 + depth * 60) * u
        self.top = random.uniform(.02, .5) * height          # fades out here
        self.phase, self.beat = random.uniform(0, 7), random.uniform(0, 7)
        self.sway = random.uniform(14, 46) * u


class Petals(Effect):
    def __init__(self, screen, size=None) -> None:
        super().__init__(screen, size)
        self.falling = [Petal(self.w, self.h, self.u, anywhere=True) for _ in range(PETALS)]
        self.resting: list[Petal] = []
        self.hearts = [Heart(self.w, self.h, self.u, anywhere=True) for _ in range(HEARTS)]
        self._sheet = None

    def changed(self, radius: int) -> None:
        for p in [p for p in self.resting if p.on_photo]:        # lay on an old photo: drift to the bottom
            self.resting.remove(p)
            p.landed, p.on_photo, p.sticks = 0.0, False, True
            p.fall = random.uniform(170, 260) * self.u
            self.falling.append(p)

    def step(self, dt: float) -> None:
        super().step(dt)
        u = self.u
        for p in self.resting:
            p.landed += dt
        self.resting = [p for p in self.resting if p.landed < REST_S]

        still = []
        for p in self.falling:
            before = p.y
            p.phase += dt * .9
            p.flip += p.flip_speed * dt
            p.angle += p.spin * dt
            p.x += math.cos(p.phase) * p.sway * dt
            p.y += p.fall * dt * (.7 + .5 * abs(math.sin(p.phase)))
            if p.sticks:
                edge = next((ry for rx, ry, rw, _ in self.rects if rx + 24 * u < p.x < rx + rw - 24 * u and before < ry <= p.y), None)
                if edge is not None or p.y >= self.h - 14 * u:
                    p.on_photo = edge is not None
                    p.y = edge - random.uniform(0, 8) * u if p.on_photo else self.h - random.uniform(8, 18) * u
                    p.landed = dt
                    self.resting.append(p)
                    continue
            if p.y <= self.h + 40 * u:
                still.append(p)
        self.falling = still + [Petal(self.w, self.h, u, anywhere=False) for _ in range(PETALS - len(still))]

        for n, h in enumerate(self.hearts):
            h.y -= h.speed * dt
            h.phase += dt * 1.1
            h.beat += dt * 2.4
            if h.y < h.top:
                self.hearts[n] = Heart(self.w, self.h, u, anywhere=False)

    def draw(self) -> None:
        if self._sheet is None:
            self._sheet = self.screen.upload(load("petals.png"))
        sheet = self._sheet
        for p in (*self.resting, *self.falling):
            if p.landed:       # seen almost edge-on, turned flat
                w, h, angle = p.size * .42, p.size, math.sin(p.angle) * .5 + math.pi / 2
                sheet.alpha = int(255 * max(0.0, min(1.0, (REST_S - p.landed) / FADE_S)))
            else:
                w, h, angle = p.size, p.size * (.25 + .75 * abs(math.cos(p.flip))), p.angle
                sheet.alpha = 242
            sheet.draw(srcrect=cell(p.cell), dstrect=(round(p.x - w / 2), round(p.y - h / 2), max(1, round(w)), max(1, round(h))),
                       angle=math.degrees(angle))
        for heart in self.hearts:
            fade_in = max(0.0, min(1.0, (self.h + 40 * self.u - heart.y) / (160 * self.u)))
            leaving = max(0.0, min(1.0, (heart.y - heart.top) / (220 * self.u)))
            s = heart.size * (1 + .05 * math.sin(heart.beat)) * (1 + (1 - leaving) * .35)
            sheet.alpha = int(242 * fade_in * leaving)
            sheet.draw(srcrect=cell(heart.cell), dstrect=(round(heart.x + math.sin(heart.phase) * heart.sway - s / 2),
                                                          round(heart.y - s / 2), round(s), round(s)),
                       angle=math.degrees(math.cos(heart.phase) * .18))
