import random
from datetime import date, datetime

import pytest
from pydantic import ValidationError

from framelink_frame.config import CalendarConfig, EffectsConfig
from framelink_frame.display import compose, effects
from framelink_frame.display.effects import confetti, petals, sleigh, snow

SCREEN = (1920, 1080)
RECTS = [(16, 67, 708, 945), (731, 67, 709, 945)]


def _snow():
    random.seed(1)
    s = snow.Snow(None, size=SCREEN)
    s.set_scene(("a", "b"), RECTS, 19)
    return s


def at(text):
    return datetime.fromisoformat(text)


def test_rules_decide_which_effect_runs():
    assert effects.active(EffectsConfig(), at("2026-12-16 12:00")) == (None, None)   # off
    assert effects.active(EffectsConfig(mode="snow"), at("2026-07-16 12:00")) == ("snow", None)   # always
    auto = EffectsConfig(mode="auto", rules=[
        {"effect": "snow", "repeat": "yearly", "start": "2000-12-24", "end": "2000-01-06"},   # over New Year
        {"effect": "petals", "repeat": "yearly", "start": "1996-06-14", "year": 1996},
        {"effect": "confetti", "repeat": "once", "start": "2026-12-26"}])
    assert effects.active(auto, at("2026-12-30 12:00")) == ("snow", None)
    assert effects.active(auto, at("2027-01-06 23:59")) == ("snow", None)
    assert effects.active(auto, at("2027-01-07 00:00")) == (None, None)
    assert effects.active(auto, at("2026-06-14 09:00")) == ("petals", 30)
    assert effects.active(auto, at("2026-12-26 09:00")) == ("confetti", None)   # the single day beats the period
    assert effects.active(auto, at("2027-12-26 09:00")) == ("snow", None)        # once is once


def test_the_default_is_snow_in_december_and_old_occasions_keep_working():
    assert effects.active(EffectsConfig(mode="auto"), at("2026-12-16 12:00")) == ("snow", None)
    assert effects.active(EffectsConfig(mode="auto"), at("2026-11-30 12:00")) == (None, None)
    old = EffectsConfig(mode="auto", occasions=[{"date": "06-14", "effect": "petals", "year": 1996},
                                                 {"date": "12-20", "effect": "confetti"}])
    assert effects.active(old, at("2026-12-16 12:00")) == ("snow", None)
    assert effects.active(old, at("2026-06-14 12:00")) == ("petals", 30)
    assert effects.active(old, at("2026-12-20 12:00")) == ("confetti", None)


def test_monthly_weekly_and_times_of_day():
    c = EffectsConfig(mode="auto", rules=[
        {"effect": "confetti", "repeat": "monthly", "start": "2000-01-28", "end": "2000-01-02"},   # the 28th to the 2nd
        {"effect": "snow", "repeat": "weekly", "days": ["fri"], "time_start": "18:00", "time_end": "02:00"}])
    assert effects.active(c, at("2026-03-30 12:00"))[0] == "confetti" and effects.active(c, at("2026-04-02 12:00"))[0] == "confetti"
    assert effects.active(c, at("2026-04-03 12:00"))[0] is None
    friday = effects.active(c, at("2026-12-25 19:00"))   # a Friday
    assert friday[0] == "snow"
    assert effects.active(c, at("2026-12-25 17:59"))[0] is None
    assert effects.active(c, at("2026-12-26 01:59"))[0] == "snow"   # after midnight still Friday's evening
    assert effects.active(c, at("2026-12-26 02:00"))[0] is None
    both = EffectsConfig(mode="auto", rules=[
        {"effect": "confetti", "repeat": "once", "start": "2026-12-25"},
        {"effect": "snow", "repeat": "once", "start": "2026-12-20", "end": "2026-12-31", "time_start": "18:00", "time_end": "22:00"}])
    assert effects.active(both, at("2026-12-25 19:00"))[0] == "snow"      # with a time of day beats all day
    assert effects.active(both, at("2026-12-25 12:00"))[0] == "confetti"


@pytest.mark.parametrize("rule", [
    {"start": "2026-02-30"}, {"start": "14.06."}, {"repeat": "once"},                      # no real date, no date
    {"repeat": "once", "start": "2026-12-26", "end": "2026-12-25"},                         # ends before it starts
    {"repeat": "weekly"}, {"repeat": "weekly", "days": ["fri"], "time_start": "18:00"},    # no days, half a time
    {"start": "2026-12-24", "effect": "rain"}])
def test_invalid_rules_are_refused(rule):
    with pytest.raises(ValidationError):
        EffectsConfig(rules=[rule])
    assert EffectsConfig(mode=False).mode == "off"   # `mode: off` in YAML


def test_a_full_cap_sinks_slowly_and_never_exceeds_its_maximum():
    s = _snow()
    cap = s.photo_caps[0]
    for x in range(int(cap.x), int(cap.x + cap.width), 4):
        cap.land(x, 100)
    full = sum(cap.h)
    assert max(cap.h) == cap.limit
    cap.settle(1 / 30)
    assert cap.sinking and 0 < full - sum(cap.h) < full * .001   # no jump
    for _ in range(int(snow.SETTLE_S * 30)):
        cap.settle(1 / 30)
    assert .2 * full < sum(cap.h) < .8 * full


def test_snow_builds_up_on_its_own():
    s = _snow()
    for _ in range(30 * 60):
        s.step(1 / 30)
    for cap in (*s.photo_caps, s.bottom):
        assert 0 < max(cap.h) <= cap.limit


def test_a_new_picture_shakes_the_caps_down_to_the_bottom():
    s = _snow()
    for cap in s.photo_caps:
        cap.h = [cap.limit] * len(cap.h)
    s.set_scene(("a", "b"), RECTS, 19)          # same picture, e.g. a calendar redraw
    assert not s.clumps and max(s.photo_caps[0].h) == s.photo_caps[0].limit
    s.set_scene(("c",), [(16, 16, 1337, 1003)], 19)
    assert s.clumps and max(s.photo_caps[0].h) == 0
    s.bottom.h = [0.0] * len(s.bottom.h)
    for _ in range(90):
        s.step(1 / 30)
    assert not s.clumps and sum(s.bottom.h) > 100


def test_outline_follows_the_photo_edge():
    s = _snow()
    cap = s.photo_caps[0]
    cap.h = [cap.limit] * len(cap.h)
    xs, ys = zip(*cap.outline())
    assert cap.x - 1 <= min(xs) and max(xs) <= cap.x + cap.width + 1
    assert 67 - cap.limit * 1.8 < min(ys) < 67 and max(ys) < 67 + 19 + cap.limit


def test_photo_rects_match_the_card_layout(tmp_path):
    from PIL import Image
    path = tmp_path / "p.jpg"
    Image.new("RGB", (900, 1200), (200, 40, 40)).save(path)
    cal = CalendarConfig(enabled=True, style="dark", edge="card")
    rects, radius = compose.photo_rects([path], SCREEN, cal, True)
    img = compose.compose_slot([path], SCREEN, cal, [], date(2026, 12, 16), info=(["a"], ["b"]))
    (x, y, w, h), = rects
    assert radius == 19
    assert img.getpixel((x + w // 2, y + 2))[0] > 150 and img.getpixel((x + w // 2, y - 3))[0] < 100


def test_the_sleigh_crosses_the_screen_now_and_then():
    s = sleigh.Sleigh(None, 1920, 1.0)
    for _ in range(30 * sleigh.FIRST_S + 2):
        s.step(1 / 30)
    assert s.flight is not None and s.position()[0] < 0
    for _ in range(30 * sleigh.FLIGHT_S + 5):
        s.step(1 / 30)
    assert s.flight is None and s.wait > sleigh.EVERY_S - 1


def test_confetti_shoots_rests_and_drops_on_a_new_picture():
    random.seed(2)
    c = confetti.Confetti(None, size=SCREEN)
    c.set_scene(("a",), RECTS, 19)
    for _ in range(30 * (confetti.FIRST_S + 8)):
        c.step(1 / 30)
    lying = [p for p in c.pieces if p.landed and p.y < 100]
    assert lying                                   # some lie on the photo edges at y=67
    c.set_scene(("b",), [(16, 16, 1337, 1003)], 19)
    assert not [p for p in lying if p.landed]
    for _ in range(30 * 30):
        c.step(1 / 30)
    assert not c.pieces                            # all gone before the next shot


def test_petals_lie_on_the_edges_and_keep_coming():
    random.seed(3)
    p = petals.Petals(None, size=SCREEN)
    p.set_scene(("a",), RECTS, 19)
    for _ in range(30 * 25):
        p.step(1 / 30)
    assert any(q.on_photo for q in p.resting) and len(p.falling) >= petals.PETALS
    p.set_scene(("b",), [(16, 16, 1337, 1003)], 19)
    assert not any(q.on_photo for q in p.resting)


def test_years_married_appear_in_the_info_line():
    from framelink_frame.display.footer import render_footer
    plain = render_footer(1400, 62, 19.2, "glass", ["Rom", "1. Mai 2020"], ["Anna"])
    noted = render_footer(1400, 62, 19.2, "glass", ["Rom", "1. Mai 2020"], ["Anna"], note="30 Jahre verheiratet")
    assert plain.tobytes() != noted.tobytes()
    assert render_footer(300, 62, 19.2, "glass", ["Rom"], ["Anna"], note="30 Jahre verheiratet" * 3).size == (300, 62)


@pytest.mark.parametrize("name", sorted(effects.EFFECTS))
def test_every_effect_runs_and_draws(name, monkeypatch):
    """No pygame here: catches typos in the drawing code, not wrong pygame calls."""
    import sys
    from unittest.mock import MagicMock

    monkeypatch.setitem(sys.modules, "pygame", MagicMock())
    random.seed(4)
    screen = MagicMock(size=SCREEN)
    effect = effects.EFFECTS[name](screen)
    effect.set_scene(("a",), RECTS, 19)
    for frame in range(30 * 35):               # long enough for the first sleigh, shot and resting petals
        effect.step(1 / 30)
        if frame % 5 == 0:
            effect.draw()
        if frame == 30 * 30:
            effect.set_scene(("b",), [(16, 16, 1337, 1003)], 19)
    assert screen.upload.called


def test_background_work_keeps_frames_coming():
    import time
    from framelink_frame.display import background

    frames = []

    def work():
        time.sleep(.2)
        return {"pixels": bytearray(range(200)), "n": 7}

    def frame():
        frames.append(1)
        time.sleep(.01)

    assert background.run(work, frame) == {"pixels": bytearray(range(200)), "n": 7}
    assert len(frames) > 3
    assert background.run(lambda: 1 / 0, frame) is None   # a failed render is skipped, not raised
