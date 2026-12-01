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
