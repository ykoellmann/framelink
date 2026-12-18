"""The sync without a registry or without iCloud: keep going, lose nothing."""
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from framelink_frame.config import config
from framelink_frame.sync import db, main
from framelink_frame.sync.cache import image_path, load_queue, save_queue
from framelink_frame.sync.icloud import PhotoMeta


def album(token):
    return SimpleNamespace(token=token, album_name=token, owner_first=None, owner_last=None)


def photo(guid, token="A"):
    return PhotoMeta(guid=guid, token=token, album_name=token, owner_first=None, owner_last=None,
                     width=1600, height=1000, captured_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                     lat=None, lon=None, best_checksum="x")


def status(code):
    request = httpx.Request("GET", "http://registry")
    return httpx.HTTPStatusError("x", request=request, response=httpx.Response(code, request=request))


def raising(exc):
    def fail(*args, **kwargs):
        raise exc
    return fail


@pytest.fixture
def world(cache_dir, monkeypatch):
    """A registry with album A and an iCloud whose content the test sets."""
    monkeypatch.setattr(config.filters, "people_share", None)
    w = SimpleNamespace(albums=[album("A")], photos={"A": [photo("p1"), photo("p2")]})

    def download(guid, url):
        image_path(guid).write_bytes(b"jpg")
        return True

    monkeypatch.setattr(main, "fetch_albums", lambda: w.albums)
    monkeypatch.setattr(main, "fetch_album_photos", lambda token, **_: w.photos.get(token, []))
    monkeypatch.setattr(main, "resolve_download_urls", lambda token, ps: {p.guid: "u" for p in ps})
    monkeypatch.setattr(main, "_download_photo", download)
    monkeypatch.setattr(main, "_send_cmd", lambda cmd: None)
    return w


def queued():
    return main.active_guids(load_queue())


@pytest.mark.parametrize("error", [httpx.ConnectError("down"), httpx.ConnectTimeout("slow"), status(502), status(530)])
def test_unreachable_registry_uses_the_last_albums(world, monkeypatch, error):
    main.run_sync()
    for p in ("p1", "p2"):
        image_path(p).unlink()
    monkeypatch.setattr(main, "fetch_albums", raising(error))
    main.run_sync()
    assert queued() == {"p1", "p2"} and image_path("p1").exists()


@pytest.mark.parametrize("error", [status(401), status(403), status(500), ValueError("not json")])
def test_an_answering_registry_that_refuses_still_aborts(world, monkeypatch, error):
    main.run_sync()
    monkeypatch.setattr(main, "fetch_albums", raising(error))
    with pytest.raises(SystemExit):
        main.run_sync()


def test_unreachable_registry_without_known_albums_aborts(world, monkeypatch):
    monkeypatch.setattr(main, "fetch_albums", raising(httpx.ConnectError("down")))
    with pytest.raises(SystemExit):
        main.run_sync()


def _cached_old_queue(guid="old"):
    db.init_db()
    image_path(guid).write_bytes(b"jpg")
    save_queue([{"type": "single", "guid": guid}])


def test_no_icloud_keeps_queue_and_cache(world, monkeypatch):
    _cached_old_queue()
    monkeypatch.setattr(main, "resolve_download_urls", raising(httpx.ConnectError("down")))
    main.run_sync()
    assert queued() == {"old"} and image_path("old").exists()


def test_failed_downloads_keep_queue_and_cache(world, monkeypatch):
    _cached_old_queue()
    monkeypatch.setattr(main, "_download_photo", lambda guid, url: False)
    main.run_sync()
    assert queued() == {"old"} and image_path("old").exists()


def test_one_failed_download_updates_the_queue_but_deletes_nothing(world, monkeypatch):
    _cached_old_queue()
    world.photos["A"] = [photo("p1"), photo("p2"), photo("p3")]
    ok = main._download_photo
    monkeypatch.setattr(main, "_download_photo", lambda g, u: g != "p3" and ok(g, u))
    main.run_sync()
    assert queued() == {"p1", "p2"} and image_path("old").exists()


def test_a_clean_sync_still_tidies_the_cache(world):
    _cached_old_queue()
    main.run_sync()
    assert queued() == {"p1", "p2"} and not image_path("old").exists()


def test_an_album_removed_in_the_registry_disappears(world):
    world.albums = [album("A"), album("B")]
    world.photos["B"] = [photo("q1", "B")]
    main.run_sync()
    db.record_view("q1")
    world.albums = [album("A")]
    main.run_sync()
    assert queued() == {"p1", "p2"} and not image_path("q1").exists()
    assert [a.token for a in db.get_albums()] == ["A"]
    assert "q1" not in {p.guid for p in db.get_all_photos()}
    assert "q1" in db.get_view_history()


def test_face_analysis_survives_an_unreachable_registry(cache_dir, monkeypatch):
    monkeypatch.setattr(main, "fetch_photo_analysis", lambda: {"p1": 0.3})
    assert main._face_areas(offline=False) == {"p1": 0.3}
    monkeypatch.setattr(main, "fetch_photo_analysis", raising(AssertionError("must not be asked")))
    assert main._face_areas(offline=True) == {"p1": 0.3}
