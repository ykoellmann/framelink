"""Confetti: two shots from the upper corners every few minutes; some pieces lie on the photo edges for a moment."""
from __future__ import annotations

import math
import random

from .base import Effect

FIRST_S = 3
EVERY_S = 300
PIECES = 130          # per shot, plus a third as drizzle
REST_S = 6            # how long a piece lies before it fades
FADE_S = 1.5
# (front, darker back)
COLORS = (((255, 212, 0), (184, 152, 0)), ((255, 51, 85), (176, 20, 46)), ((47, 140, 255), (22, 87, 170)),
          ((46, 204, 85), (23, 130, 51)), ((177, 77, 255), (114, 42, 173)), ((255, 138, 0), (179, 95, 0)))


class Piece:
    def __init__(self, u: float, x: float, y: float, vx: float, vy: float) -> None:
        roll = random.random()
        self.kind = "ribbon" if roll < .08 else "dot" if roll < .22 else "paper"
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.color = random.randrange(len(COLORS))
        self.w, self.h = random.uniform(10, 15) * u, random.uniform(15, 24) * u
        self.angle, self.spin = random.uniform(0, 7), random.uniform(-3, 3)
        self.flip, self.flip_speed = random.uniform(0, 7), random.uniform(4, 11)
        self.fall, self.sway = random.uniform(95, 175) * u, random.uniform(30, 90) * u
        self.phase = random.uniform(0, 7)
        self.sticks = random.random() < .45
        self.bottom_only = False
        self.landed = 0.0          # seconds it has been lying, 0 = in the air


class Confetti(Effect):
    def __init__(self, screen, size=None) -> None:
        super().__init__(screen, size)
        self.pieces: list[Piece] = []
        self.queued: list[tuple[float, int]] = []     # (time, cannon: -1 left, 1 right, 0 drizzle)
        self.wait = FIRST_S
        self._textures = None

    def shoot(self) -> None:
        self.queued += [(self.time, -1), (self.time + .35, 1)]
        self.queued += [(self.time + 1 + random.random() * 3, 0) for _ in range(PIECES // 3)]

    def _fire(self, cannon: int) -> None:
        u = self.u
        if not cannon:
            self.pieces.append(Piece(u, random.uniform(0, self.w), -20 * u, random.uniform(-40, 40) * u, random.uniform(40, 120) * u))
            return
        for _ in range(PIECES // 2):
            speed, a = random.uniform(350, 1900) * u, random.uniform(-.25, .75)
            x = -10 * u if cannon < 0 else self.w + 10 * u
            self.pieces.append(Piece(u, x, random.uniform(30, 110) * u, -cannon * speed * math.cos(a), speed * math.sin(a) - 120 * u))

    def changed(self, radius: int) -> None:
        for p in self.pieces:
            if p.landed and p.y < self.h - 20 * self.u:          # lay on an old photo: drop to the bottom
                p.landed, p.bottom_only, p.sticks = 0.0, True, True
                p.fall = random.uniform(230, 390) * self.u
                p.vx, p.vy = random.uniform(-60, 60) * self.u, random.uniform(0, 90) * self.u

    def step(self, dt: float) -> None:
        super().step(dt)
        self.wait -= dt
        if self.wait <= 0:
            self.shoot()
            self.wait = EVERY_S
        due = [c for at, c in self.queued if at <= self.time]
        self.queued = [(at, c) for at, c in self.queued if at > self.time]
        for cannon in due:
            self._fire(cannon)

        u, drag = self.u, math.exp(-2.1 * dt)
        for p in self.pieces:
            if p.landed:
                p.landed += dt
                continue
            before = p.y
            p.vx *= drag
            p.vy = p.fall + (p.vy - p.fall) * drag              # air brakes the shot, then it floats down
            p.phase += dt * 2.2
            p.flip += p.flip_speed * dt
            p.angle += p.spin * dt
            slow = abs(p.vx) < 90 * u
            p.x += (p.vx + (math.sin(p.phase) * p.sway if slow else 0)) * dt
            p.y += p.vy * dt * (.75 + .5 * abs(math.cos(p.flip)) if slow else 1)
            if p.sticks and slow:
                edge = None if p.bottom_only else next(
                    (ry for rx, ry, rw, _ in self.rects if rx + 14 * u < p.x < rx + rw - 14 * u and before < ry <= p.y), None)
                if edge is not None or p.y >= self.h - random.uniform(3, 14) * u:
                    p.y = (edge if edge is not None else self.h - 3 * u) - random.uniform(0, 5 if edge is not None else 9) * u
                    p.landed = dt
                    p.angle = math.pi / 2 + random.uniform(-.35, .35)
        self.pieces = [p for p in self.pieces if p.y < self.h + 40 * u and p.landed < REST_S + FADE_S]

    def draw(self) -> None:
        if self._textures is None:
            self._textures = {"paper": self.screen.upload(_white()), "dot": self.screen.upload(_dot()),
                              "ribbon": self.screen.upload(_ribbon())}
        for p in self.pieces:
            flip = .45 if p.landed else math.cos(p.flip)
            texture = self._textures[p.kind]
            texture.color = COLORS[p.color][0 if flip >= 0 else 1]
            texture.alpha = int(255 * max(0.0, min(1.0, (REST_S + FADE_S - p.landed) / FADE_S))) if p.landed else 255
            if p.kind == "ribbon":
                w, h = p.w * 1.4, p.h * 3
            elif p.kind == "dot":
                w, h = p.w * 1.1, max(3 * self.u, abs(flip) * p.w * 1.1)
            else:
                w, h = p.w, max(2 * self.u, abs(flip) * p.h)
            texture.draw(dstrect=(round(p.x - w / 2), round(p.y - h / 2), max(1, round(w)), max(1, round(h))),
                         angle=math.degrees(p.angle))


def _white():
    import pygame

    s = pygame.Surface((8, 8), pygame.SRCALPHA)
    s.fill((255, 255, 255, 255))
    return s


def _dot():
    import pygame

    s = pygame.Surface((48, 48), pygame.SRCALPHA)
    s.fill((255, 255, 255, 0))
    pygame.draw.circle(s, (255, 255, 255, 255), (24, 24), 23)
    return pygame.transform.smoothscale(s, (16, 16))


def _ribbon():
    """A curled streamer."""
    import pygame

    s = pygame.Surface((56, 192), pygame.SRCALPHA)
    s.fill((255, 255, 255, 0))
    points = [(28 + math.sin(i * 1.1 / 2) * 20, 8 + i * 176 / 24) for i in range(25)]
    for x, y in points:
        pygame.draw.circle(s, (255, 255, 255, 255), (round(x), round(y)), 7)
    pygame.draw.lines(s, (255, 255, 255, 255), False, points, 13)
    return pygame.transform.smoothscale(s, (28, 96))
