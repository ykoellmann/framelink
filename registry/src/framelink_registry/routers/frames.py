from __future__ import annotations

from datetime import timezone

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import require_api_key
from ..database import get_db
from ..models import Frame, _utcnow
from ..schemas import FrameRead

router = APIRouter(prefix="/api/frames", tags=["frames"], dependencies=[Depends(require_api_key)])


async def record_frame(
    x_frame_name: str | None = Header(None, max_length=64),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Dependency for the endpoints frames poll. Use it after require_api_key."""
    if not x_frame_name:
        return
    try:
        await db.merge(Frame(name=x_frame_name, last_seen=_utcnow()))
        await db.commit()
    except IntegrityError:  # two first requests of a new frame at once: the other one stored it
        await db.rollback()


@router.get("", response_model=list[FrameRead])
async def list_frames(db: AsyncSession = Depends(get_db)) -> list[Frame]:
    return list(await db.scalars(select(Frame).order_by(Frame.name)))


@router.get("/health")
async def frames_health(
    max_age_minutes: int = Query(180, ge=1),
    name: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """For a monitor such as Uptime Kuma: 200 if the frame (or every known frame) was in contact within
    max_age_minutes, else 503. Frames poll about hourly. Needs the API key like everything else."""
    query = select(Frame) if name is None else select(Frame).where(Frame.name == name)
    now = _utcnow()
    ages = {
        f.name: round((now - f.last_seen.replace(tzinfo=f.last_seen.tzinfo or timezone.utc)).total_seconds() / 60)
        for f in await db.scalars(query)
    }
    ok = bool(ages) and all(age <= max_age_minutes for age in ages.values())
    return JSONResponse({"ok": ok, "minutes_since_last_contact": ages}, status_code=200 if ok else 503)
