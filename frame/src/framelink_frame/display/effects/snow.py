"""
Snow: soft flakes, caps that grow on the photo edges and along the bottom of the screen.
A cap that reaches its maximum settles slowly while new snow keeps landing; when the photo changes,
the caps on the old photos slide off and pile up at the bottom. Sizes are px on a 1920 px wide screen.
"""
from __future__ import annotations

import math
import random

from .base import Effect
from .sleigh import Sleigh

FLAKES = 140
CAP_PHOTO = 18        # maximum height of the cap on a photo
CAP_BOTTOM = 18       # … and along the bottom edge (higher would reach the info line)
GROW = 3.0            # how fast caps build up
SETTLE_S = 45         # a full cap sinks over this many seconds
STEP = 4              # width of one cap column
REBUILD_S = 1.5       # a cap picture is redrawn at most this often (it grows slowly)

# (diameter, blobs, alpha): two small far dots, two puffs, one larger out-of-focus one
KINDS = ((5, 1, 175), (7, 1, 205), (10, 3, 235), (13, 3, 220), (19, 4, 140))
KIND_WEIGHTS = (35, 35, 14, 11, 5)


def _noise(seed: float):
    """Smooth 0..1 noise, so caps are uneven but not jagged."""
    return lambda x: .5 + .25 * math.sin(x / 47 + seed) + .15 * math.sin(x / 19 + seed * 2.7) + .1 * math.sin(x / 113 + seed * 5)


def _rnd(n: float) -> float:
    """Fixed pseudo-random 0..1 per n, so the surface does not flicker between redraws."""
    v = math.sin(n * 91.7) * 43758.5
    return v - math.floor(v)


class Cap:
    """Snow lying on one edge: a height per column above `base` (the y of the edge there)."""

    def __init__(self, x: float, base: list[float], shape: list[float], limit: float, step: float, hangs: bool) -> None:
        self.x, self.base, self.shape, self.limit, self.step, self.hangs = x, base, shape, limit, step, hangs
        self.width = (len(base) - 1) * step
        self.h = [0.0] * len(base)
        self.sinking: list[float] | None = None   # px per second and column while settling
        self.left = 0.0
        self.version = 0

    def column(self, x: float) -> int:
        return max(0, min(len(self.h) - 1, round((x - self.x) / self.step)))

    def height(self, x: float) -> float:
        return self.h[self.column(x)]

    def land(self, x: float, amount: float) -> None:
        i = self.column(x)
        for k in range(-5, 6):
            j = i + k
            if 0 <= j < len(self.h):
                self.h[j] = min(self.limit, self.h[j] + amount * self.shape[j] * math.exp(-k * k / 9))
        self.version += 1

    def settle(self, dt: float) -> None:
        if self.sinking is None:
            if max(self.h) < self.limit * .98:
                return
            noise = _noise(random.uniform(0, 100))
            self.sinking = [h * (.25 + .5 * noise(i * self.step / 2)) / SETTLE_S for i, h in enumerate(self.h)]
            self.left = SETTLE_S
        self.h = [max(0.0, h - rate * dt) for h, rate in zip(self.h, self.sinking)]
        self.version += 1
        self.left -= dt
        if self.left <= 0:
            self.sinking = None

    def outline(self) -> list[tuple[float, float]]:
        """Closed polygon in screen coordinates: soft mounds on top, an uneven lower edge sagging over the photo."""
        last = len(self.h) - 1
        lumps, i, n = [], 0, 0
        while i < last:
            lumps.append(i)
            i = min(last, i + 4 + int(_rnd(n + self.x) * 8))
            n += 1
        lumps.append(last)

        def curve(a, c, b):
            return [tuple((1 - t) ** 2 * a[k] + 2 * (1 - t) * t * c[k] + t * t * b[k] for k in (0, 1))
                    for t in (1 / 5, 2 / 5, 3 / 5, 4 / 5, 1)]

        def top(i):
            return (self.x + i * self.step, self.base[i] - self.h[i])

        def sag(v):
            return min(self.limit * .45, self.h[v] * .35) * (.3 + _rnd(v)) if self.hangs else 0.0

        points = [(self.x, self.base[0]), top(0)]
        for k in range(1, len(lumps)):
            i, j = lumps[k - 1], lumps[k]
            m = (i + j) // 2
            bulge = self.h[m] * (.25 + .5 * _rnd(k + self.x))
            points += curve(top(i), (self.x + m * self.step, self.base[m] - self.h[m] - bulge), top(j))
        for k in range(len(lumps) - 1, -1, -1):
            i, j = lumps[k], lumps[min(len(lumps) - 1, k + 1)]
            m = (i + j) // 2
            start = points[-1]
            end = (self.x + i * self.step, self.base[i] + sag(i) * .4)
            points += curve(start, (self.x + m * self.step, self.base[m] + sag(m) * 1.6), end)
        return points


class Flake:
    def __init__(self, width: float, height: float, u: float, anywhere: bool) -> None:
        self.kind = random.choices(range(len(KINDS)), KIND_WEIGHTS)[0]
        near = self.kind >= 2
        self.size = KINDS[self.kind][0] * u * random.uniform(.85, 1.15)
        self.speed = u * (random.uniform(65, 105) if near else random.uniform(35, 65))
        self.x = random.uniform(0, width)
        self.y = random.uniform(0, height) if anywhere else -self.size
        self.phase = random.uniform(0, 7)
        self.sway = u * random.uniform(8, 30)
        self.angle = random.uniform(0, 360)
        self.spin = random.uniform(-25, 25)

    @property
    def swayed_x(self) -> float:
        return self.x + math.sin(self.phase) * self.sway


class Snow(Effect):
    def __init__(self, screen, size: tuple[int, int] | None = None) -> None:
        super().__init__(screen, size)
        self.photo_caps: list[Cap] = []
        self.sleigh = Sleigh(screen, self.w, self.u)
        columns = int(self.w // (STEP * self.u)) + 1
        noise = _noise(9)
        self.bottom = Cap(0, [self.h] * columns, [.2 + .9 * noise(i * STEP / 2) for i in range(columns)],
                          CAP_BOTTOM * self.u, self.w / (columns - 1), hangs=False)
        self.flakes = [Flake(self.w, self.h, self.u, anywhere=True) for _ in range(FLAKES)]
        self.clumps: list[list[float]] = []       # [x, y, vx, vy, size, snow]
        self._sprites = None
        self._pictures: dict[int, tuple] = {}     # id(cap) -> (version, drawn at, texture, rect)
        self._pending = None                      # (cap, version, outline) waiting to be drawn

    # ------------------------------------------------------------------ simulation

    def changed(self, radius: int) -> None:
        """A new picture shakes the caps off."""
        self._shake_off()
        self.photo_caps = [self._photo_cap(n, rect, radius) for n, rect in enumerate(self.rects)]
        self._pictures = {k: v for k, v in self._pictures.items() if k == id(self.bottom)}
        self._pending = None

    def _photo_cap(self, n: int, rect, radius: float) -> Cap:
        x, y, w, _ = rect
        columns = max(2, int(w // (STEP * self.u)) + 1)
        step = w / (columns - 1)
        noise = _noise(n * 3 + 1)
        base, shape = [], []
        for i in range(columns):
            edge = min(i * step, w - i * step)                 # follow the rounded corner
            drop = radius - math.sqrt(radius ** 2 - (radius - edge) ** 2) if edge < radius else 0.0
            base.append(y + drop)
            shape.append((.15 + .95 * noise(i * STEP)) * min(1.0, .25 + edge / (60 * self.u)))
        return Cap(x, base, shape, CAP_PHOTO * self.u, step, hangs=True)

    def _shake_off(self) -> None:
        for cap in self.photo_caps:
            for i in range(0, len(cap.h), 2):
                h = cap.h[i]
                if h > 2 * self.u:
                    self.clumps.append([cap.x + i * cap.step, cap.base[i] - h / 2,
                                        random.uniform(-30, 30) * self.u, random.uniform(0, 40) * self.u,
                                        min(18 * self.u, h + 4 * self.u), h * .38])

    def step(self, dt: float) -> None:
        super().step(dt)
        self.sleigh.step(dt)
        wind = self.u * (12 * math.sin(self.time * .11) + 8 * math.sin(self.time * .047 + 2))
        for n, f in enumerate(self.flakes):
            before = f.y
            f.y += f.speed * dt
            f.phase += dt
            f.angle += f.spin * dt
            f.x = (f.x + wind * (f.size / (10 * self.u)) * dt) % self.w
            if self._lands(n, f, before) or f.y > self.h + f.size:
                self.flakes[n] = Flake(self.w, self.h, self.u, anywhere=False)
        for cap in (*self.photo_caps, self.bottom):
            cap.settle(dt)

        falling = []
        for clump in self.clumps:
            x, y, vx, vy, size, snow = clump
            vy += 900 * self.u * dt
            x, y = x + vx * dt, y + vy * dt
            if y >= self.h - self.bottom.height(x):
                self.bottom.land(x, snow)
            else:
                falling.append([x, y, vx, vy, size, snow])
        self.clumps = falling

    def _lands(self, n: int, f: Flake, before: float) -> bool:
        """About half of the flakes can stick to a photo edge, two thirds to the bottom; the rest drift past."""
        x, amount = f.swayed_x, f.size / 2 * GROW
        if n % 2 == 0:
            for cap, (rx, ry, rw, _) in zip(self.photo_caps, self.rects):
                if rx < x < rx + rw and before < ry - cap.height(x) <= f.y:
                    cap.land(x, amount * .45)
                    return True
        if n % 3 != 0 and f.y >= self.h - CAP_BOTTOM * self.u * .6:
            self.bottom.land(x, amount * .35)
            return True
        return False

    # ------------------------------------------------------------------ drawing

    def draw(self) -> None:
        if self._sprites is None:
            self._sprites = [self.screen.upload(_sprite(d * 4, blobs, alpha)) for d, blobs, alpha in KINDS]
        for f in self.flakes:
            x = f.swayed_x
            over_photo = any(rx < x < rx + rw and ry < f.y < ry + rh for rx, ry, rw, rh in self.rects)
            sprite = self._sprites[f.kind]
            sprite.alpha = 165 if over_photo else 255
            sprite.draw(dstrect=(round(x - f.size / 2), round(f.y - f.size / 2), round(f.size), round(f.size)), angle=f.angle)

        self._rebuild()
        for cap in (*self.photo_caps, self.bottom):
            _, _, texture, rect = self._pictures.get(id(cap), (0, 0, None, None))
            if texture:
                self._draw_cap(texture, rect)

        for x, y, _, _, size, _ in self.clumps:
            sprite = self._sprites[2]
            sprite.alpha = 255
            sprite.draw(dstrect=(round(x - size / 2), round(y - size / 2), round(size), round(size)))
        self.sleigh.draw(self._sprites[0])

    def _rebuild(self) -> None:
        """Redraw at most one cap, in two halves on two frames (outline, then picture), so no frame comes late."""
        if self._pending:
            cap, version, points = self._pending
            picture, rect = _cap_picture(cap, points)
            self._pictures[id(cap)] = (version, self.time, self.screen.upload(picture) if picture else None, rect)
            self._pending = None
            return
        for cap in (*self.photo_caps, self.bottom):
            version, drawn = self._pictures.get(id(cap), (-1, -REBUILD_S))[:2]
            if version != cap.version and self.time - drawn >= REBUILD_S:
                self._pending = (cap, cap.version, cap.outline() if max(cap.h) >= .5 else [])
                return

    def _draw_cap(self, texture, rect) -> None:
        """One white shape drawn three times: soft shadow, blue-grey underside, snow. The graphics chip does the colouring."""
        x, y, w, h = rect
        for offset, color, alpha in ((5, (10, 20, 40), 90), (2.5, (192, 209, 233), 255), (0, (255, 255, 255), 255)):
            texture.color, texture.alpha = color, alpha
            texture.draw(dstrect=(x, round(y + offset * self.u), w, h))


def _sprite(size: int, blobs: int, alpha: int):
    """A flake: one soft dot, or a few merged ones (a small puff, no crystal shapes). Drawn large, scaled down on screen."""
    import pygame

    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    sprite.fill((255, 255, 255, 0))
    for n in range(blobs):
        r = size // 2 if blobs == 1 else int(size * random.uniform(.24, .34))
        blob = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
        blob.fill((255, 255, 255, 0))
        for i in range(r, 0, -1):
            pygame.draw.circle(blob, (255, 255, 255, int(alpha * min(1.0, 1.7 * (1 - (i - 1) / r)))), (r, r), i)
        angle = 2 * math.pi * n / blobs + random.uniform(-.5, .5)
        off = 0 if blobs == 1 else size * .2
        sprite.blit(blob, (size / 2 + off * math.cos(angle) - r, size / 2 + off * math.sin(angle) - r))
    return sprite


def _cap_picture(cap: Cap, outline: list):
    """(white shape, rect on screen) of a cap; (None, None) while it is bare. Kept cheap: the Pi redraws it while animating."""
    import pygame

    if not outline:
        return None, None
    left, width = int(cap.x), int(math.ceil(cap.width))
    top = int(min(cap.base) - cap.limit * 1.6 - 4)
    height = int(max(cap.base) + cap.limit * .8 + 8) - top
    points = [(x - left, y - top) for x, y in outline]

    snow = pygame.Surface((width, height), pygame.SRCALPHA)
    snow.fill((255, 255, 255, 0))
    pygame.draw.polygon(snow, (255, 255, 255, 255), points)
    pygame.draw.aalines(snow, (255, 255, 255, 255), True, points)      # soft edge
    return snow, (left, top, width, height)
