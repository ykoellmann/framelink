"""
Anonymous reader for current-style iCloud album links (photos.icloud.com/shared/album/<token>).

Same two steps as the iCloud web page for a visitor without Apple ID:
  1. resolve the link -> short-lived access token and the database host (valid ~20 minutes)
  2. query the album's records with that token; every photo is a CPLMaster (files) plus a
     CPLAsset (date, location) record, and the master carries ready-made download URLs.
Legacy links (www.icloud.com/sharedalbum/#B...) keep using sync/icloud.py's sharedstreams code.
"""
from __future__ import annotations

import base64
import json
import plistlib

import httpx

_CK = "https://ckdatabasews.icloud.com/database/1/com.apple.photos.cloud/production"
_HEADERS = {"Content-Type": "text/plain;charset=UTF-8"}
_PAGE = 200
_MAX_PAGES = 100  # shortcut: ~10k photos per album, raise if an album gets bigger

_QUERY = {
    "recordType": "CPLAssetAndMasterByAssetDateWithoutHiddenOrDeleted",
    "filterBy": [{"fieldName": "direction", "comparator": "EQUALS",
                  "fieldValue": {"value": "DESCENDING", "type": "STRING"}}],
}


def is_cloudkit_token(token: str) -> bool:
    """Current links carry tokens starting with "0"; legacy public-website tokens start with A or B."""
    return token.startswith("0")


def photo_guid(record_name: str) -> str:
    """File-safe, collision-free id for the cache (record names are base64 and contain / and +)."""
    return "ck-" + record_name.replace("/", "_").replace("+", "-")


def _post(client: httpx.Client, url: str, body: dict, params: dict | None = None) -> dict:
    resp = client.post(url, params=params, content=json.dumps(body), headers=_HEADERS)
    resp.raise_for_status()
    return resp.json()


def fetch_album(token: str) -> tuple[dict, list[tuple[str, dict, dict]]]:
    """Return (resolve result, [(guid, master fields, asset fields), ...]) for one album."""
    with httpx.Client(timeout=30) as client:
        res = _post(client, f"{_CK}/public/records/resolve?remapEnums=true",
                    {"shortGUIDs": [{"value": token}]})["results"][0]
        access = res.get("anonymousPublicAccess")
        if not access or res.get("requireAppleLogin"):
            raise ValueError(f"album is not publicly readable: {res.get('reason') or res.get('serverErrorCode') or 'no public access'}")

        url = f"{access['databasePartition']}/database/1/com.apple.photos.cloud/production/shared/records/query"
        params = {"remapEnums": "true", "sharing_url_key": token, "publicAccessAuthToken": access["token"]}
        records: list[dict] = []
        marker = None
        for _ in range(_MAX_PAGES):
            body = {"query": _QUERY, "zoneID": res["zoneID"], "resultsLimit": _PAGE}
            if marker:
                body["continuationMarker"] = marker
            data = _post(client, url, body, params)
            records += data.get("records", [])
            marker = data.get("continuationMarker")
            if not marker:
                break

    masters = {r["recordName"]: r["fields"] for r in records if r.get("recordType") == "CPLMaster"}
    items = []
    for r in records:
        if r.get("recordType") != "CPLAsset":
            continue
        ref = (r["fields"].get("masterRef") or {}).get("value", {}).get("recordName")
        if ref in masters:
            items.append((photo_guid(ref), masters[ref], r["fields"]))
    return res, items


def value(fields: dict, name: str):
    return (fields.get(name) or {}).get("value")


def location(asset_fields: dict) -> tuple[float, float] | None:
    """Latitude/longitude from the asset's locationEnc (base64 binary plist with lat/lon)."""
    raw = value(asset_fields, "locationEnc")
    if not raw:
        return None
    try:
        loc = plistlib.loads(base64.b64decode(raw))
        lat, lon = float(loc["lat"]), float(loc["lon"])
    except Exception:
        return None
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0.0, 0.0) else None


def download_url(master_fields: dict) -> str | None:
    """URL of the medium JPEG (about 1536 px on the long side, plenty for a 1080p screen).
    A photo that already is a JPEG gets no medium version, its original is used instead."""
    for res in ("resJPEGMedRes", "resOriginalRes"):
        if res == "resOriginalRes" and value(master_fields, "itemType") != "public.jpeg":
            continue
        url = (value(master_fields, res) or {}).get("downloadURL")
        if url:
            return url.replace("${f}", "public.jpeg")
    return None


def size(master_fields: dict) -> tuple[int, int]:
    """Width and height of the picture download_url() points to."""
    for prefix in ("resJPEGMed", "resOriginal"):
        w, h = value(master_fields, prefix + "Width"), value(master_fields, prefix + "Height")
        if w and h:
            return int(w), int(h)
    return 0, 0
