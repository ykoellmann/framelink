"""
Framelink sync service — run by a systemd timer (or directly for testing).

Flow:
  1. Fetch album list from the registry (unreachable: use the albums it listed last)
  2. Upsert albums into local DB
  3. Refresh metadata from iCloud for stale albums (>24 h since last sync)
  4. Build display queue using time-decay score-based selection
  5. Download images for queue slots not yet cached
  6. Write queue.json for the display service
  7. Evict stale images from disk
  8. Signal display service to reload queue

Usage:
    framelink-sync          (from installed entry point)
    python -m framelink_frame.sync.main
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import httpx

from .. import ipc
from ..config import config
from . import db
from .cache import (analysis_path, atomic_write_text, cache_size_mb, evict_stale_images, image_path,
                    is_downloaded, load_queue, save_queue)
from .icloud import fetch_album_photos, resolve_download_urls
from .trim import trim_black_bars
from .queue import build_queue, active_guids, needed_cache_size
from .registry import fetch_albums, fetch_photo_analysis

log = logging.getLogger(__name__)

_CMD_FILE = ipc.cmd_file()


def _send_cmd(cmd: str) -> None:
    try:
        _CMD_FILE.write_text(cmd)
    except OSError as e:
        log.warning("Could not write IPC command %r: %s", cmd, e)


def _download_photo(guid: str, url: str) -> bool:
    """Download one photo to the local image cache. Returns True on success."""
    dest = image_path(guid)
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=True) as resp:
            resp.raise_for_status()
            with dest.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    fh.write(chunk)
        try:
            if trim_black_bars(dest):
                log.info("Cut black bars off %s", guid)
        except Exception:   # the photo is fine as it is
            log.warning("Could not check %s for black bars", guid, exc_info=True)
        return True
    except Exception:
        log.exception("Download failed for guid=%s", guid)
        if dest.exists():
            dest.unlink()
        return False


def _unreachable(exc: Exception) -> bool:
    """No connection to the registry. 502 and up is a proxy or tunnel saying the same."""
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 502
    return isinstance(exc, (httpx.NetworkError, httpx.TimeoutException))


def _face_areas(offline: bool) -> dict[str, float]:
    """The registry's face analysis, or the last one it delivered."""
    areas = {} if offline else fetch_photo_analysis()
    if areas:
        atomic_write_text(analysis_path(), json.dumps(areas))
        return areas
    try:
        return json.loads(analysis_path().read_text())
    except (OSError, ValueError):
        return {}


def run_sync() -> None:
    start = time.monotonic()
    log.info("=== Sync started ===")

    db.init_db()

    # ------------------------------------------------------------------ 1+2
    # Fetch albums from registry, upsert into DB
    # ------------------------------------------------------------------
    offline = False
    try:
        albums = fetch_albums()
    except Exception as exc:
        albums = db.get_albums() if _unreachable(exc) else []
        if not albums:
            log.exception("Registry request failed — aborting sync")
            sys.exit(1)
        offline = True
        log.warning("Registry unreachable, using the %d album(s) it listed last", len(albums))

    if not albums:
        log.info("No albums registered — nothing to sync")
        return

    for album in albums:
        db.upsert_album(
            album.token, album.album_name, album.owner_first, album.owner_last
        )

    if not offline:
        removed = db.remove_other_albums({a.token for a in albums})
        if removed:
            log.info("Removed %d album(s) the registry no longer lists", removed)

    # ------------------------------------------------------------------ 3
    # Refresh metadata from iCloud for albums not synced in the last 24 h
    # ------------------------------------------------------------------
    stale_tokens = db.get_albums_needing_sync(older_than_hours=24.0)
    log.info("%d album(s) need metadata refresh", len(stale_tokens))

    albums_by_token = {a.token: a for a in albums}
    for token in stale_tokens:
        album = albums_by_token.get(token)
        if not album:
            continue
        try:
            photos = fetch_album_photos(
                token=album.token,
                album_name=album.album_name,
                owner_first=album.owner_first,
                owner_last=album.owner_last,
            )
            db.upsert_photos(photos)
            db.mark_album_synced(token)
            log.info("Metadata refreshed: album %s (%d photos)", token[:8], len(photos))
        except Exception:
            log.exception("Failed to refresh metadata for album %s — skipping", token[:8])

    # ------------------------------------------------------------------ 4
    # Build display queue using score-based selection
    # ------------------------------------------------------------------
    cache_size = needed_cache_size(config.rotation.interval_minutes)
    max_slots  = max(1, cache_size // 2)

    all_photos = {p.guid: p for p in db.get_all_photos()}
    if config.filters.people_share is not None:
        areas = _face_areas(offline)
        for guid, photo in all_photos.items():
            photo.face_area = areas.get(guid)
        log.info("Face analysis for %d of %d photo(s)", len(areas.keys() & all_photos.keys()), len(all_photos))
    history    = db.get_view_history()

    log.info(
        "Selecting up to %d slot(s) (%d photos) from pool of %d",
        max_slots, cache_size, len(all_photos),
    )

    slots = build_queue(all_photos, view_history=history, max_slots=max_slots)
    needed = active_guids(slots)

    # ------------------------------------------------------------------ 5
    # Download missing images
    # ------------------------------------------------------------------
    missing = [g for g in needed if not is_downloaded(g)]
    log.info(
        "Queue needs %d photo(s); %d cached, %d to download",
        len(needed), len(needed) - len(missing), len(missing),
    )

    download_errors = 0
    if missing:
        by_token: dict[str, list[str]] = {}
        for guid in missing:
            p = all_photos.get(guid)
            if p:
                by_token.setdefault(p.token, []).append(guid)

        download_ok = download_fail = 0
        for token, guids in by_token.items():
            try:
                token_photos = [all_photos[g] for g in guids if g in all_photos]
                urls = resolve_download_urls(token, token_photos)
            except Exception:
                log.exception("Could not resolve download URLs for token %s", token[:8])
                download_errors += 1
                continue

            for guid in guids:
                url = urls.get(guid)
                if not url:
                    log.warning("No download URL for guid=%s", guid)
                    continue
                if _download_photo(guid, url):
                    db.set_local_path(guid, str(image_path(guid)))
                    download_ok += 1
                else:
                    download_fail += 1
                    download_errors += 1

        log.info("Downloads: %d ok, %d failed", download_ok, download_fail)

    # ------------------------------------------------------------------ 6+7
    # Write the queue with what is really there, then tidy the cache. Without a connection to iCloud
    # the current queue and the cached images must survive.
    # ------------------------------------------------------------------
    ready = [s for s in slots if all(is_downloaded(g) for g in active_guids([s]))]
    if load_queue() and (not all_photos or (slots and not ready)
                         or (download_errors and len(ready) * 2 < len(slots))):
        log.warning("Only %d of %d new slot(s) available — keeping the current queue", len(ready), len(slots))
        return

    save_queue(ready)
    if not download_errors:
        keep = active_guids(ready)
        evict_stale_images(keep)
        db.evict_stale_local_paths(keep)

    # ------------------------------------------------------------------ 8
    # Signal display service
    # ------------------------------------------------------------------
    elapsed = time.monotonic() - start
    log.info(
        "=== Sync done in %.1fs — %d slot(s), %.1f MB cached ===",
        elapsed, len(ready), cache_size_mb(),
    )

    _send_cmd("reload-queue")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    run_sync()


if __name__ == "__main__":
    main()
