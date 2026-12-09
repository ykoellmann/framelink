import random
from datetime import datetime, timedelta, timezone
from itertools import groupby

import pytest

from framelink_frame.config import config
from framelink_frame.sync import queue
from framelink_frame.sync.icloud import PhotoMeta

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def _photo(guid, token="alb", at=T0, portrait=True):
    return PhotoMeta(guid=guid, token=token, album_name=token, owner_first=None, owner_last=None,
                     width=3 if portrait else 4, height=4 if portrait else 3, captured_at=at)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    random.seed(3)
    monkeypatch.setattr(config.layout, "portrait_pairing", True)
    monkeypatch.setattr(config.layout, "pair_same_scene_seconds", 15)
    monkeypatch.setattr(config.layout, "portrait_pair_preference", "same_album_same_day")
    monkeypatch.setattr(config.rotation, "order", "random")
    monkeypatch.setattr(config.filters, "album_shares", {})
    monkeypatch.setattr(config.filters, "excluded_albums", [])


def _pairs(photos, runs=30):
    seen = []
    for _ in range(runs):
        seen.append([frozenset(s["guids"]) for s in queue.build_queue(photos) if s["type"] == "pair"])
    return seen


def test_shots_taken_seconds_apart_are_not_paired_even_on_the_same_day():
    # a and a2: same scene, same day. b: same day, hours later. Without the rule a could pair with a2.
    photos = {p.guid: p for p in (_photo("a"), _photo("a2", at=T0 + timedelta(seconds=7)),
                                  _photo("b", at=T0 + timedelta(hours=3)))}
    for pairs in _pairs(photos):
        assert frozenset({"a", "a2"}) not in pairs
        assert len(pairs) == 1          # the third portrait pairs with one of them, the other stays single


def test_the_rule_also_holds_across_albums():
    photos = {p.guid: p for p in (_photo("a", "one"), _photo("a2", "two", at=T0 + timedelta(seconds=3)))}
    assert [s["type"] for s in queue.build_queue(photos)] == ["single", "single"]


def test_photos_further_apart_or_without_dates_still_pair(monkeypatch):
    assert [s["type"] for s in queue.build_queue({p.guid: p for p in (_photo("a"), _photo("b", at=T0 + timedelta(seconds=16)))})] == ["pair"]
    undated = {p.guid: p for p in (_photo("a", at=None), _photo("b", at=None))}
    assert [s["type"] for s in queue.build_queue(undated)] == ["pair"]


def test_rule_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(config.layout, "pair_same_scene_seconds", 0)
    photos = {p.guid: p for p in (_photo("a"), _photo("a2", at=T0 + timedelta(seconds=2)))}
    assert [s["type"] for s in queue.build_queue(photos)] == ["pair"]


def test_albums_are_mixed_evenly_not_in_runs(monkeypatch):
    monkeypatch.setattr(config.layout, "portrait_pairing", False)
    photos = {}
    for token, n in (("a", 78), ("b", 42)):
        for i in range(n):
            photos[f"{token}{i}"] = _photo(f"{token}{i}", token, portrait=False)
    for _ in range(30):
        seq = [photos[s["guid"]].token for s in queue.build_queue(photos, max_slots=120)]
        assert max(len(list(g)) for _, g in groupby(seq)) <= 3
