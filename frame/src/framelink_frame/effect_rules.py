"""Which effect runs when: the rules of an EffectsConfig (no pygame, the web UI uses it too)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .config import WEEKDAYS

NAMES = ("snow", "confetti", "petals")


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _in_range(x, start, end) -> bool:
    """x between start and end, a range that wraps (Dec 24 to Jan 6, day 28 to day 3) included."""
    return start <= x <= end if start <= end else x >= start or x <= end


def _on_day(rule, day: date) -> bool:
    if rule.repeat == "weekly":
        return WEEKDAYS[day.weekday()] in rule.days
    start = date.fromisoformat(rule.start)
    end = date.fromisoformat(rule.end or rule.start)
    if rule.repeat == "once":
        return start <= day <= end
    if rule.repeat == "yearly":
        return _in_range((day.month, day.day), (start.month, start.day), (end.month, end.day))
    return _in_range(day.day, start.day, end.day)


def _on(rule, now: datetime) -> bool:
    if not rule.time_start:
        return _on_day(rule, now.date())
    minute, start, end = now.hour * 60 + now.minute, _minutes(rule.time_start), _minutes(rule.time_end)
    if start <= end:
        return start <= minute < end and _on_day(rule, now.date())
    # over midnight: the part after midnight belongs to the day the rule started on
    return (minute >= start and _on_day(rule, now.date())) or (minute < end and _on_day(rule, now.date() - timedelta(days=1)))


def _length(rule) -> int:
    """How many days the rule covers once: the shorter one is the more exact."""
    if rule.repeat == "weekly":
        return 1
    start, end = date.fromisoformat(rule.start), date.fromisoformat(rule.end or rule.start)
    if rule.repeat == "once":
        return (end - start).days + 1
    if rule.repeat == "yearly":   # in a leap year, so that Feb 29 exists
        return (date(2000, end.month, end.day) - date(2000, start.month, start.day)).days % 366 + 1
    return (end.day - start.day) % 31 + 1


def active(config, now: datetime) -> tuple[str | None, int | None]:
    """
    (effect to show, years married) for an EffectsConfig at the local time `now`. Mode "auto": the effect of the
    rule that fits now. When several fit, the more exact one wins: with a time of day before all day, then the
    shorter period, then the one higher up. The years are set while rose petals of a yearly rule with a first
    year are shown (a wedding day).
    """
    fits = [(not r.time_start, _length(r), i, r) for i, r in enumerate(config.rules) if _on(r, now)]
    rule = min(fits, key=lambda f: f[:3])[3] if fits else None
    if config.mode == "auto":
        name = rule.effect if rule else None
    else:
        name = config.mode if config.mode in NAMES else None
    married = rule and rule.effect == name == "petals" and rule.repeat == "yearly" and rule.year and now.year > rule.year
    return name, now.year - rule.year if married else None
