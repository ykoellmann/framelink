import sys
import types

import pytest

from framelink_frame.display import transition
from framelink_frame.display.main import in_period


def test_periods_over_midnight():
    assert in_period(9 * 60, 8 * 60, 22 * 60)
    assert not in_period(22 * 60, 8 * 60, 22 * 60)   # end is exclusive
    assert in_period(23 * 60, 18 * 60, 2 * 60)
    assert in_period(1 * 60, 18 * 60, 2 * 60)
    assert not in_period(12 * 60, 18 * 60, 2 * 60)
    assert not in_period(0, 0, 0)


class Rect:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.topleft = (x, y)


class Surface:
    def __init__(self, name, log):
        self.name, self.log, self.alpha = name, log, None

    def get_size(self):
        return 1920, 1080

    def set_alpha(self, a):
        self.alpha = a

    def blit(self, src, pos, area=None):
        self.log.append((src.name, src.alpha, None if area is None else (area.x, area.w)))


@pytest.fixture
def screen_log(monkeypatch):
    log, clock = [], [0.0]
    flips = []

    def flip():   # one frame takes 300 ms, like a slow Pi
        flips.append(1)
        clock[0] += 0.3

    monkeypatch.setitem(sys.modules, "pygame", types.SimpleNamespace(Rect=Rect, display=types.SimpleNamespace(flip=flip)))
    monkeypatch.setattr(transition.time, "monotonic", lambda: clock[0])
    return log, flips


def test_slow_hardware_gets_fewer_frames_not_a_longer_fade(screen_log):
    log, flips = screen_log
    transition.fade(Surface("screen", log), Surface("old", log), Surface("new", log), 1000)
    assert len(flips) == 5   # frames at 0, 0.3, 0.6, 0.9 s and the final picture
    assert log[-1] == ("new", None, None)


def test_sidebar_switches_at_once_while_the_photo_blends(screen_log):
    log, _ = screen_log
    transition.fade(Surface("screen", log), Surface("old", log), Surface("new", log), 1000, area_w=1440)
    assert log[0] == ("new", None, (1440, 480))                    # sidebar opaque, already the new one
    assert ("old", None, (0, 1440)) in log                          # photo area: old picture ...
    assert all(area == (0, 1440) for name, alpha, area in log if name == "new" and alpha is not None)  # ... blended only there
