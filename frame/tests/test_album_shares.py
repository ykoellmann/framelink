import random
from collections import Counter

import pytest

from framelink_frame.config import FiltersConfig, config
from framelink_frame.sync import queue
from framelink_frame.sync.icloud import PhotoMeta


def _photos(**albums):
    out = {}
    for token, n in albums.items():
        for i in range(n):
            g = f"{token}-{i}"
            out[g] = PhotoMeta(guid=g, token=token, album_name=token, owner_first=None, owner_last=None,
                               width=4, height=3, captured_at=None)
    return out


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    random.seed(1)
    monkeypatch.setattr(config.layout, "portrait_pairing", False)
    monkeypatch.setattr(config.rotation, "order", "random")
    monkeypatch.setattr(config.filters, "excluded_albums", [])


def _share_of(monkeypatch, shares, photos, token, max_slots, runs=400):
    monkeypatch.setattr(config.filters, "album_shares", shares)
    seen = Counter()
    for _ in range(runs):
        slots = queue.build_queue(photos, max_slots=max_slots)
        assert len(slots) == max_slots
        seen.update(photos[s["guid"]].token == token for s in slots)
    return seen[True] / (runs * max_slots)


def test_a_big_album_is_held_to_its_share(monkeypatch):
    photos = _photos(cats=500, family=50)
    assert _share_of(monkeypatch, {"cats": 20}, photos, "cats", max_slots=20) == pytest.approx(0.20, abs=0.01)


def test_share_is_right_on_average_even_with_four_slots(monkeypatch):
    photos = _photos(cats=500, family=50)
    assert _share_of(monkeypatch, {"cats": 20}, photos, "cats", max_slots=4) == pytest.approx(0.20, abs=0.03)


def test_a_small_album_with_a_large_share_repeats(monkeypatch):
    photos = _photos(cats=3, family=300)
    assert _share_of(monkeypatch, {"cats": 50}, photos, "cats", max_slots=20, runs=20) == pytest.approx(0.5, abs=0.01)


def test_shares_above_100_are_scaled(monkeypatch):
    photos = _photos(a=100, b=100, c=100)
    assert _share_of(monkeypatch, {"a": 90, "b": 90}, photos, "a", max_slots=10) == pytest.approx(0.5, abs=0.01)
    assert _share_of(monkeypatch, {"a": 90, "b": 90}, photos, "c", max_slots=10, runs=20) == 0


def test_excluded_and_unknown_albums_are_ignored(monkeypatch):
    photos = _photos(cats=10, family=10)
    monkeypatch.setattr(config.filters, "excluded_albums", ["cats"])
    assert _share_of(monkeypatch, {"cats": 50, "gone": 30}, photos, "cats", max_slots=6, runs=20) == 0


@pytest.mark.parametrize("bad", [0, 101, "viel"])
def test_invalid_share_is_rejected(bad):
    with pytest.raises(ValueError):
        FiltersConfig.model_validate({"album_shares": {"a": bad}})
