"""Look at the photos of an album once and keep what the face detection saw."""
from __future__ import annotations

import asyncio
import logging

import httpx
from sqlalchemy import delete, select

from . import faces
from .database import AsyncSessionLocal
from .icloud import fetch_cloudkit_thumbs, is_cloudkit_token
from .models import PhotoAnalysis

log = logging.getLogger(__name__)
_lock = asyncio.Lock()   # one analysis at a time: the detector is shared and the work is CPU-bound
_BATCH = 50


async def analyze_album(token: str) -> int:
    """Analyse the photos of one album that were not analysed yet; forget the ones that left it.
    Returns how many were added. Only current-style links (legacy albums are not analysed)."""
    if not is_cloudkit_token(token):
        return 0
    async with _lock:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            thumbs = await fetch_cloudkit_thumbs(client, token)
            async with AsyncSessionLocal() as db:
                known = set((await db.scalars(select(PhotoAnalysis.guid).where(PhotoAnalysis.token == token))).all())
            rows: list[PhotoAnalysis] = []
            added = 0

            async def flush() -> None:
                nonlocal added
                async with AsyncSessionLocal() as db:
                    db.add_all(rows)
                    await db.commit()
                added += len(rows)
                rows.clear()

            for guid, url in thumbs.items():
                if guid in known:
                    continue
                try:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    count, area = await asyncio.to_thread(faces.largest_face_area, resp.content)
                except Exception as exc:   # tried again at the next refresh
                    log.warning("analysis of %s failed: %s", guid[:14], exc)
                    continue
                rows.append(PhotoAnalysis(guid=guid, token=token, face_count=count, face_area=area))
                if len(rows) >= _BATCH:
                    await flush()
            if rows:
                await flush()

        async with AsyncSessionLocal() as db:
            await db.execute(delete(PhotoAnalysis).where(PhotoAnalysis.token == token, PhotoAnalysis.guid.notin_(thumbs)))
            await db.commit()
    if added:
        log.info("analysed %d photo(s) of album %s", added, token[:8])
    return added


async def analyze_album_safely(token: str) -> None:
    """For background use: a failure is logged, never raised."""
    try:
        await analyze_album(token)
    except Exception:
        log.exception("analysis of album %s failed", token[:8])
