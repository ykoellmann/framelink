from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import require_api_key
from ..database import get_db
from ..models import PhotoAnalysis
from .frames import record_frame

router = APIRouter(prefix="/api/photo-analysis", tags=["photos"], dependencies=[Depends(require_api_key)])


@router.get("", dependencies=[Depends(record_frame)])
async def photo_analysis(db: AsyncSession = Depends(get_db)) -> dict:
    """{"photos": {photo id: {"faces": n, "area": share of the picture the largest face covers}}}"""
    rows = (await db.scalars(select(PhotoAnalysis))).all()
    return {"photos": {r.guid: {"faces": r.face_count, "area": r.face_area} for r in rows}}
