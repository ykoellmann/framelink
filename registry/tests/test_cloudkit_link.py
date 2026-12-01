import httpx
import pytest
import respx

from framelink_registry import icloud
from framelink_registry.icloud import extract_token, fetch_album_metadata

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


def _pair(i):
    return [{"recordType": "CPLMaster", "recordName": f"m{i}"}, {"recordType": "CPLAsset", "recordName": f"a{i}"}]


def test_new_link_format_is_recognised():
    assert extract_token(f"https://photos.icloud.com/shared/album/{TOKEN}") == TOKEN
    assert extract_token(f"https://photos.icloud.com/shared/album/{TOKEN}/") == TOKEN
    assert icloud.is_cloudkit_token(TOKEN)


def test_old_formats_still_work_and_invites_still_fail():
    assert extract_token("https://www.icloud.com/sharedalbum/#B0Pq9abcdefghij") == "B0Pq9abcdefghij"
    assert extract_token("https://www.icloud.com/photos/#B0Pq9abcdefghij") == "B0Pq9abcdefghij"
    assert extract_token("https://share.icloud.com/photos/0a1-b2c3-d4e5-f6g7-h8i9") is None
    assert extract_token("https://example.com/shared/album/" + TOKEN) is None
    assert not icloud.is_cloudkit_token("B0Pq9abcdefghij")


@respx.mock
async def test_metadata_counts_assets_over_pages():
    respx.post(RESOLVE).mock(return_value=httpx.Response(200, json=_resolve()))
    respx.post(QUERY).mock(side_effect=[
        httpx.Response(200, json={"records": _pair(1) + _pair(2), "continuationMarker": "next"}),
        httpx.Response(200, json={"records": _pair(3)}),
    ])

    meta = await fetch_album_metadata(TOKEN)

    assert meta == {"album_name": "Rom", "owner_first": "Max", "owner_last": "Muster", "photo_count": 3}


@respx.mock
async def test_metadata_rejects_album_that_needs_login():
    respx.post(RESOLVE).mock(return_value=httpx.Response(200, json=_resolve(requireAppleLogin=True)))

    with pytest.raises(ValueError, match="not publicly readable"):
        await fetch_album_metadata(TOKEN)


@respx.mock
async def test_post_album_with_new_link(client, monkeypatch):
    respx.post(RESOLVE).mock(return_value=httpx.Response(200, json=_resolve()))
    respx.post(QUERY).mock(return_value=httpx.Response(200, json={"records": _pair(1)}))
    respx.route(host="test").pass_through()  # the app itself, served in-process

    r = await client.post("/api/albums", json={"url": f"https://photos.icloud.com/shared/album/{TOKEN}"})

    assert r.status_code == 201, r.text
    assert (r.json()["token"], r.json()["album_name"], r.json()["photo_count"]) == (TOKEN, "Rom", 1)

    again = await client.post("/api/albums", json={"url": f"https://photos.icloud.com/shared/album/{TOKEN}"})
    assert again.status_code == 409
