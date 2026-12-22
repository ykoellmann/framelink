import base64
import plistlib
from datetime import datetime, timezone

import httpx
import pytest
import respx

from framelink_frame.sync import cloudkit, icloud

TOKEN = "0abcDEFghiJKLmnoPQRstuvwx"
RESOLVE = "https://ckdatabasews.icloud.com/database/1/com.apple.photos.cloud/production/public/records/resolve"
QUERY = "https://p1-ckdatabasews.icloud.com/database/1/com.apple.photos.cloud/production/shared/records/query"


def _resolve(**over):
    res = {
        "zoneID": {"zoneName": "z", "ownerRecordName": "o", "zoneType": "REGULAR_CUSTOM_ZONE"},
        "anonymousPublicAccess": {"token": "tok", "databasePartition": "https://p1-ckdatabasews.icloud.com"},
        "requireAppleLogin": False,
        "ownerIdentity": {"nameComponents": {"givenName": "Max", "familyName": "Muster"}},
        "share": {"fields": {"cloudkit.title": {"value": "Rom"}}},
    }
    res.update(over)
    return {"results": [res]}


def _f(value):
    return {"value": value}


def _loc(lat, lon):
    return base64.b64encode(plistlib.dumps({"lat": lat, "lon": lon}, fmt=plistlib.FMT_BINARY)).decode()


def _photo(name, *, w=1536, h=2048, item="public.heic", duration=0, loc=(41.9, 12.5)):
    master = {
        "recordType": "CPLMaster", "recordName": name,
        "fields": {
            "itemType": _f(item), "resJPEGMedWidth": _f(w), "resJPEGMedHeight": _f(h),
            "resJPEGMedRes": _f({"downloadURL": f"https://cvws.example/B/{name[:2]}/${{f}}?o=1"}),
        },
    }
    asset = {
        "recordType": "CPLAsset", "recordName": f"asset-{name}",
        "fields": {
            "masterRef": _f({"recordName": name}), "assetDate": _f(1658781699756), "duration": _f(duration),
            "locationEnc": _f(_loc(*loc)),
        },
    }
    return [master, asset]


def _original_jpeg(name, *, w=1600, h=1200, orientation=1, item="public.jpeg"):
    """A JPEG photo: iCloud makes no medium version of it, only thumbnail and original."""
    master, asset = _photo(name, item=item)
    for k in ("resJPEGMedWidth", "resJPEGMedHeight", "resJPEGMedRes"):
        del master["fields"][k]
    master["fields"].update({"resOriginalWidth": _f(w), "resOriginalHeight": _f(h),
                             "resOriginalRes": _f({"downloadURL": f"https://cvws.example/O/{name}/${{f}}?o=1"})})
    asset["fields"]["orientation"] = _f(orientation)
    return [master, asset]


def _mock(*pages):
    respx.post(RESOLVE).mock(return_value=httpx.Response(200, json=_resolve()))
    return respx.post(QUERY).mock(side_effect=[httpx.Response(200, json=p) for p in pages])


@respx.mock
def test_photos_are_mapped_and_videos_skipped():
    _mock({"records": _photo("AB/cd+ef") + _photo("Vid", item="com.apple.quicktime-movie", duration=4)})

    photos = icloud.fetch_album_photos(TOKEN, None, None, None)

    assert len(photos) == 1
    p = photos[0]
    assert p.guid == "ck-AB_cd-ef"  # file-safe
    assert (p.width, p.height, p.is_portrait) == (1536, 2048, True)
    assert (p.album_name, p.display_owner) == ("Rom", "Max Muster")
    assert p.captured_at == datetime(2022, 7, 25, 20, 41, 39, 756000, tzinfo=timezone.utc)
    assert (p.lat, p.lon) == (41.9, 12.5)


@respx.mock
def test_registry_values_win_over_icloud_values():
    _mock({"records": _photo("AAAA")})

    p = icloud.fetch_album_photos(TOKEN, "Eigener Name", "Erika", "Beispiel")[0]

    assert (p.album_name, p.display_owner) == ("Eigener Name", "Erika Beispiel")


@respx.mock
def test_pages_are_followed():
    route = _mock(
        {"records": _photo("AAAA"), "continuationMarker": "next"},
        {"records": _photo("BBBB")},
    )

    photos = icloud.fetch_album_photos(TOKEN, None, None, None)

    assert [p.guid for p in photos] == ["ck-AAAA", "ck-BBBB"]
    assert b"next" in route.calls[1].request.content


@respx.mock
def test_download_urls_only_for_requested_photos():
    _mock({"records": _photo("AAAA") + _photo("BBBB")}, {"records": _photo("AAAA") + _photo("BBBB")})
    photos = icloud.fetch_album_photos(TOKEN, None, None, None)

    urls = icloud.resolve_download_urls(TOKEN, [photos[0]])

    assert list(urls) == ["ck-AAAA"]
    assert urls["ck-AAAA"] == "https://cvws.example/B/AA/public.jpeg?o=1"


@respx.mock
def test_query_carries_the_access_token():
    route = _mock({"records": []})

    icloud.fetch_album_photos(TOKEN, None, None, None)

    params = route.calls[0].request.url.params
    assert params["publicAccessAuthToken"] == "tok" and params["sharing_url_key"] == TOKEN


@respx.mock
def test_album_that_needs_login_is_rejected():
    respx.post(RESOLVE).mock(return_value=httpx.Response(200, json=_resolve(requireAppleLogin=True)))

    with pytest.raises(ValueError, match="not publicly readable"):
        icloud.fetch_album_photos(TOKEN, None, None, None)


def test_token_kinds():
    assert cloudkit.is_cloudkit_token(TOKEN)
    assert not cloudkit.is_cloudkit_token("B0Pq9abcdefghij")  # legacy public-website token


@pytest.mark.parametrize("lat,lon", [(0.0, 0.0), (91.0, 10.0), (10.0, 181.0)])
def test_invalid_locations_are_ignored(lat, lon):
    assert cloudkit.location({"locationEnc": _f(_loc(lat, lon))}) is None
    assert cloudkit.location({}) is None


@respx.mock
def test_a_jpeg_photo_without_medium_version_is_shown_from_its_original():
    _mock({"records": _original_jpeg("Jp") + _photo("He")})

    photos = {p.guid: p for p in icloud.fetch_album_photos(TOKEN, None, None, None)}

    assert (photos["ck-Jp"].width, photos["ck-Jp"].height) == (1600, 1200)
    assert (photos["ck-He"].width, photos["ck-He"].height) == (1536, 2048)   # medium version still wins


@respx.mock
def test_original_download_url_is_resolved_like_the_medium_one():
    _mock({"records": _original_jpeg("Jp")}, {"records": _original_jpeg("Jp")})
    photos = icloud.fetch_album_photos(TOKEN, None, None, None)
    urls = icloud.resolve_download_urls(TOKEN, photos)
    assert urls == {"ck-Jp": "https://cvws.example/O/Jp/public.jpeg?o=1"}


@respx.mock
@pytest.mark.parametrize("record", [_original_jpeg("Rot", orientation=6), _original_jpeg("Heic", item="public.heic")])
def test_originals_that_cannot_be_shown_as_they_are_stay_out(record):
    _mock({"records": record})
    assert icloud.fetch_album_photos(TOKEN, None, None, None) == []
