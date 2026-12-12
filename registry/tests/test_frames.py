async def test_frame_is_recorded_only_with_header(client):
    await client.get("/api/albums")
    assert (await client.get("/api/frames")).json() == []
    for _ in range(2):
        await client.get("/api/albums", headers={"X-Frame-Name": "frame"})
    await client.get("/api/calendar/entries?ids=a&from=2026-01-01&to=2026-01-02", headers={"X-Frame-Name": "kitchen"})
    assert [f["name"] for f in (await client.get("/api/frames")).json()] == ["frame", "kitchen"]


async def test_wrong_key_records_nothing(client):
    r = await client.get("/api/albums", headers={"X-API-Key": "wrong", "X-Frame-Name": "evil"})
    assert r.status_code == 401
    assert (await client.get("/api/frames")).json() == []


async def test_admin_page_is_served_without_key(client):
    r = await client.get("/admin", headers={"X-API-Key": ""})
    assert r.status_code == 200 and "Framelink" in r.text


async def test_health_is_503_until_a_frame_reports_and_200_while_it_does(client):
    r = await client.get("/api/frames/health")
    assert (r.status_code, r.json()["ok"]) == (503, False)          # no frame has ever reported
    await client.get("/api/albums", headers={"X-Frame-Name": "frame"})
    r = await client.get("/api/frames/health")
    assert (r.status_code, r.json()["ok"]) == (200, True)
    assert r.json()["minutes_since_last_contact"]["frame"] <= 1


async def test_health_goes_red_when_a_frame_falls_silent(client):
    from datetime import timedelta
    from framelink_registry.database import AsyncSessionLocal
    from framelink_registry.models import Frame, _utcnow

    async with AsyncSessionLocal() as db:
        db.add_all([Frame(name="quiet", last_seen=_utcnow() - timedelta(hours=5)), Frame(name="fresh", last_seen=_utcnow())])
        await db.commit()
    assert (await client.get("/api/frames/health")).status_code == 503                      # one frame is silent
    assert (await client.get("/api/frames/health?name=fresh")).status_code == 200            # ... but not this one
    assert (await client.get("/api/frames/health?name=quiet&max_age_minutes=400")).status_code == 200
    assert (await client.get("/api/frames/health?name=nobody")).status_code == 503
    assert (await client.get("/api/frames/health", headers={"X-API-Key": "wrong"})).status_code == 401

