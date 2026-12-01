from __future__ import annotations

from fastapi import APIRouter, Depends, Header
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
