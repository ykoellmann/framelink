import random
from collections import Counter

import httpx
import pytest
import respx

from framelink_frame.config import FiltersConfig, config
from framelink_frame.sync import queue, registry
from framelink_frame.sync.icloud import PhotoMeta


def _album(token, n, people=0, portrait=False, unanalysed=0):
    """n photos; the first `people` have a big face, `unanalysed` more have no analysis."""
    out = {}
    for i in range(n):
        g = f"{token}{i}"
        area = 0.08 if i < people else (None if i < people + unanalysed else 0.0)
        out[g] = PhotoMeta(guid=g, token=token, album_name=token, owner_first=None, owner_last=None,
                           width=3 if portrait else 4, height=4 if portrait else 3, captured_at=None, face_area=area)
    return out


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    random.seed(5)
    monkeypatch.setattr(config.layout, "portrait_pairing", False)
    monkeypatch.setattr(config.rotation, "order", "random")
    monkeypatch.setattr(config.filters, "album_shares", {})
    monkeypatch.setattr(config.filters, "excluded_albums", [])
    monkeypatch.setattr(config.filters, "people_min_face_area", 0.02)


def _people_fraction(monkeypatch, photos, share, album=None, max_slots=20, runs=300):
    monkeypatch.setattr(config.filters, "people_share", share)
    seen = Counter()
    for _ in range(runs):
        for s in queue.build_queue(photos, max_slots=max_slots):
            p = photos[s["guid"]]
            if album is None or p.token == album:
                seen[queue._is_people(p)] += 1
    return seen[True] / sum(seen.values())


def test_people_share_is_held_inside_an_album(monkeypatch):
    photos = _album("fam", 200, people=20)       # 10 % of the photos show people
    assert _people_fraction(monkeypatch, photos, 60) == pytest.approx(0.6, abs=0.02)


def test_it_is_right_on_average_even_with_four_slots(monkeypatch):
    photos = _album("fam", 200, people=20)
    assert _people_fraction(monkeypatch, photos, 50, max_slots=4) == pytest.approx(0.5, abs=0.04)


def test_an_album_without_people_is_left_alone(monkeypatch):
    photos = {**_album("fam", 100, people=30), **_album("cats", 100)}
    monkeypatch.setattr(config.filters, "people_share", 80)
    seen = Counter(photos[s["guid"]].token for _ in range(200) for s in queue.build_queue(photos, max_slots=10))
    assert seen["cats"] / sum(seen.values()) == pytest.approx(0.5, abs=0.03)   # still by photo count


def test_not_analysed_photos_count_as_without_people(monkeypatch):
    photos = _album("fam", 100, people=10, unanalysed=50)
    assert _people_fraction(monkeypatch, photos, 40) == pytest.approx(0.4, abs=0.02)


def test_off_changes_nothing(monkeypatch):
    photos = _album("fam", 200, people=20)
    assert _people_fraction(monkeypatch, photos, None) == pytest.approx(0.1, abs=0.03)


def test_people_portraits_are_paired_among_themselves(monkeypatch):
    monkeypatch.setattr(config.layout, "portrait_pairing", True)
    photos = _album("fam", 60, people=20, portrait=True)
    monkeypatch.setattr(config.filters, "people_share", 50)
    for _ in range(30):
        for s in queue.build_queue(photos, max_slots=10):
            if s["type"] == "pair":
                assert len({queue._is_people(photos[g]) for g in s["guids"]}) == 1


@pytest.mark.parametrize("bad", [-1, 101])
def test_invalid_share_is_rejected(bad):
    with pytest.raises(ValueError):
        FiltersConfig.model_validate({"people_share": bad})


@respx.mock
def test_registry_client_returns_areas_and_survives_a_missing_endpoint():
    url = config.registry.url.rstrip("/") + "/api/photo-analysis"
    respx.get(url).mock(return_value=httpx.Response(200, json={"photos": {"ck-a": {"faces": 2, "area": 0.07}}}))
    assert registry.fetch_photo_analysis() == {"ck-a": 0.07}
    respx.get(url).mock(return_value=httpx.Response(404))   # registry without the analysis
    assert registry.fetch_photo_analysis() == {}
