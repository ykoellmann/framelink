import sys
import types
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from framelink_frame.config import ActivePeriod
from framelink_frame.display import transition
from framelink_frame.display.main import is_active


def _p(start, end, *days):
    return ActivePeriod(start=start, end=end, **({"days": list(days)} if days else {}))


def _at(day, hh, mm=0):   # 2026-11-30 is a Monday
    return datetime(2026, 11, 30, hh, mm) + timedelta(days=day)


def test_period_without_days_applies_every_day_and_end_is_exclusive():
    p = [_p("08:00", "22:00")]
    assert all(is_active(p, _at(d, 9)) for d in range(7))
    assert not is_active(p, _at(0, 22))


def test_weekdays_pick_their_own_slot():
    p = [_p("07:00", "09:00", "mon", "fri"), _p("10:00", "23:00", "sat", "sun")]
    assert is_active(p, _at(0, 8)) and is_active(p, _at(4, 8))
    assert not is_active(p, _at(1, 8))       # Tuesday
    assert is_active(p, _at(5, 11)) and not is_active(p, _at(0, 11))


def test_over_midnight_belongs_to_the_starting_day():
    p = [_p("18:00", "02:00", "fri")]
    assert is_active(p, _at(4, 23))          # Friday evening
    assert is_active(p, _at(5, 1))           # Saturday night
    assert not is_active(p, _at(4, 1))       # Friday night belongs to Thursday
    assert not is_active(p, _at(5, 19))
    assert is_active([_p("18:00", "02:00", "sun")], _at(0, 1))   # Sunday -> Monday


def test_no_periods_or_no_days_means_never():
    assert not is_active([], _at(0, 12))
    assert not is_active([ActivePeriod(days=[])], _at(0, 12))


@pytest.mark.parametrize("bad", ["", "8", "25:00", "12:60"])
def test_bad_times_are_rejected(bad):
    with pytest.raises(ValidationError):
        ActivePeriod(start=bad)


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
