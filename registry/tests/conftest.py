import os
import tempfile

# Must happen before the app is imported: settings/engine are module-level.
_tmp = tempfile.mkdtemp(prefix="framelink-test-")
os.environ["FRAMELINK_DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp}/test.db"
os.environ["FRAMELINK_API_KEY"] = "test-key"
os.environ["FRAMELINK_TIMEZONE"] = "Europe/Berlin"

import httpx  # noqa: E402
import pytest  # noqa: E402

from framelink_registry.database import Base, engine  # noqa: E402
from framelink_registry.main import app  # noqa: E402

HEADERS = {"X-API-Key": "test-key"}


@pytest.fixture
async def client():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # No lifespan: no scheduler, no iCloud/ICS access
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=HEADERS
    ) as c:
        yield c
    await engine.dispose()


@pytest.fixture(autouse=True)
def frozen_today(monkeypatch):
    """The calendar tests use dates around 2026-11-21 and a window of days around "today": fix the clock,
    or they fail as soon as the real date moves on."""
    from datetime import datetime as real_datetime
    from zoneinfo import ZoneInfo

    class Frozen(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 21, 12, 0, tzinfo=tz or ZoneInfo("UTC"))

    from framelink_registry import jobs
    from framelink_registry.routers import calendar
    for module in (jobs, calendar):
        monkeypatch.setattr(module, "datetime", Frozen)
