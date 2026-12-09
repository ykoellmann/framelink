import httpx
import pytest
import respx
from sqlalchemy import select

from framelink_registry import analysis, faces
from framelink_registry.database import AsyncSessionLocal
from framelink_registry.icloud import photo_guid
from framelink_registry.models import PhotoAnalysis

from .test_cloudkit_link import QUERY, RESOLVE, TOKEN, _resolve

THUMB = "https://cvws.example/B/{name}/thumb.jpeg?o=1"


def _master(name):
    url = "https://cvws.example/B/" + name.replace("/", "~") + "/${f}?o=1"
    return {"recordType": "CPLMaster", "recordName": name,
            "fields": {"resJPEGThumbRes": {"value": {"downloadURL": url}}}}


def _mock_album(*names):
    respx.post(RESOLVE).mock(return_value=httpx.Response(200, json=_resolve()))
    respx.post(QUERY).mock(return_value=httpx.Response(200, json={"records": [_master(n) for n in names]}))


def _mock_thumbs(*names, content=b"face"):
    return [respx.get(url__startswith="https://cvws.example/B/" + n.replace("/", "~") + "/")
            .mock(return_value=httpx.Response(200, content=content)) for n in names]


@pytest.fixture(autouse=True)
def fake_detector(monkeypatch):
    # the real model is covered separately; here a "face" thumbnail has one face covering 4 %
    monkeypatch.setattr(faces, "largest_face_area", lambda jpeg: (1, 0.04) if jpeg == b"face" else (0, 0.0))


async def _rows():
    async with AsyncSessionLocal() as db:
        return {r.guid: r for r in (await db.scalars(select(PhotoAnalysis))).all()}


@respx.mock
async def test_photos_are_analysed_once_and_get_the_frames_id(client):
    _mock_album("AB/cd+ef", "plain")
    routes = _mock_thumbs("AB/cd+ef") + _mock_thumbs("plain", content=b"none")

    assert await analysis.analyze_album(TOKEN) == 2
    rows = await _rows()
    assert set(rows) == {photo_guid("AB/cd+ef"), photo_guid("plain")} and photo_guid("AB/cd+ef") == "ck-AB_cd-ef"
    assert (rows["ck-AB_cd-ef"].face_count, rows["ck-AB_cd-ef"].face_area) == (1, 0.04)
    assert rows["ck-plain"].face_count == 0

    assert await analysis.analyze_album(TOKEN) == 0          # nothing new: no thumbnail is fetched again
    assert [r.call_count for r in routes] == [1, 1]


@respx.mock
async def test_a_photo_that_left_the_album_is_forgotten(client):
    _mock_album("a", "b")
    _mock_thumbs("a", "b")
    await analysis.analyze_album(TOKEN)
    respx.reset()
    _mock_album("a")
    await analysis.analyze_album(TOKEN)
    assert set(await _rows()) == {"ck-a"}


@respx.mock
async def test_a_failed_download_is_retried_next_time(client):
    _mock_album("a")
    respx.get(url__startswith="https://cvws.example/B/a/").mock(return_value=httpx.Response(500))
    assert await analysis.analyze_album(TOKEN) == 0
    respx.get(url__startswith="https://cvws.example/B/a/").mock(return_value=httpx.Response(200, content=b"face"))
    assert await analysis.analyze_album(TOKEN) == 1


async def test_legacy_albums_are_skipped(client):
    assert await analysis.analyze_album("B0Pq9abcdefghij") == 0


async def test_api_lists_what_was_seen_and_needs_the_key(client):
    async with AsyncSessionLocal() as db:
        db.add(PhotoAnalysis(guid="ck-a", token=TOKEN, face_count=2, face_area=0.07))
        await db.commit()
    r = await client.get("/api/photo-analysis")
    assert r.json() == {"photos": {"ck-a": {"faces": 2, "area": 0.07}}}
    assert (await client.get("/api/photo-analysis", headers={"X-API-Key": "wrong"})).status_code in (401, 403)


def test_the_real_model_loads_and_finds_nothing_in_an_empty_picture(monkeypatch):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    monkeypatch.undo()   # use the real detector, not the fake
    assert faces.MODEL.exists()
    jpeg = cv2.imencode(".jpg", np.zeros((120, 160, 3), np.uint8))[1].tobytes()
    assert faces.largest_face_area(jpeg) == (0, 0.0)
    with pytest.raises(ValueError):
        faces.largest_face_area(b"not a picture")
