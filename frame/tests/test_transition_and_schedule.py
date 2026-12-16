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


class Texture:
    def __init__(self, name, log):
        self.name, self.log, self.alpha = name, log, 255

    def draw(self, srcrect=None, dstrect=None):
        self.log.append((self.name, self.alpha, None if srcrect is None else (srcrect[0], srcrect[2])))


class Surface:
    def __init__(self, name):
        self.name = name

    def get_size(self):
        return 1920, 1080


class Screen:
    """One frame takes 300 ms, like a slow Pi."""

    def __init__(self, clock):
        self.clock, self.log, self.frames = clock, [], 0
        self.base = None

    def upload(self, surface):
        return Texture(surface.name, self.log)

    def present(self):
        self.frames += 1
        self.clock[0] += 0.3


@pytest.fixture
def screen(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(transition.time, "monotonic", lambda: clock[0])
    return Screen(clock)


def test_slow_hardware_gets_fewer_frames_not_a_longer_fade(screen):
    transition.fade(screen, Surface("old"), Surface("new"), 1000)
    assert screen.frames == 5   # frames at 0, 0.3, 0.6, 0.9 s and the final picture
    assert screen.log[-1] == ("new", 255, None)


def test_sidebar_switches_at_once_while_the_photo_blends(screen):
    transition.fade(screen, Surface("old"), Surface("new"), 1000, area_w=1440)
    assert screen.log[:3] == [("old", 255, (0, 1440)), ("new", 0, (0, 1440)), ("new", 255, (1440, 480))]
    assert all(area == (0, 1440) for name, alpha, area in screen.log[:-1] if name == "new" and alpha < 255)


def test_cut_shows_the_new_picture_at_once(screen):
    transition.cut(screen, Surface("new"))
    assert screen.log == [("new", 255, None)] and screen.frames == 1
