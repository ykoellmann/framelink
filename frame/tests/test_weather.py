import json
import threading

import httpx
import pytest
import respx
import yaml
from datetime import date

from framelink_frame.config import Config
from framelink_frame.sync import cache, calendar_sync, weather
from framelink_frame.webui import main as webui

DAILY = {"daily": {"time": ["2026-11-21", "2026-11-22"], "weather_code": [63, 3], "temperature_2m_max": [8.6, 7.2],
                   "temperature_2m_min": [2.4, 1.1], "precipitation_probability_max": [80, None],
                   "wind_speed_10m_max": [17.6, 9.0]}}


@respx.mock
def test_fetch_days_maps_codes_and_rounds():
    respx.get(weather.FORECAST).respond(json=DAILY)
    d = weather.fetch_days(53.55, 10.0, "Europe/Berlin")
    assert d[0] == {"date": "2026-11-21", "icon": "rain", "text": "Regen", "hi": 9, "lo": 2, "rain": 80, "wind": 18}
    assert d[1]["rain"] is None and d[1]["icon"] == "cloud"


def cfg(**w):
    return Config.model_validate({"registry": {"url": "http://r.test", "api_key": "k"},
                                  "calendar": {"enabled": False}, "weather": w})


@respx.mock
def test_calendar_sync_stores_the_forecast_and_keeps_it_when_the_request_fails(cache_dir, monkeypatch):
    monkeypatch.setattr(calendar_sync, "today_in", lambda tz: date(2026, 11, 21))
    route = respx.get(weather.FORECAST).respond(json=DAILY)
    c = cfg(enabled=True, place="Hamburg", latitude=53.55, longitude=10.0)
    assert calendar_sync.run_once(c) is True
    assert json.loads(cache.calendar_path().read_text())["weather"]["days"][0]["hi"] == 9
    route.respond(500)
    assert calendar_sync.run_once(c) is False                       # alter Stand bleibt, nichts neu gezeichnet
    assert "weather" in json.loads(cache.calendar_path().read_text())
    assert calendar_sync.run_once(cfg()) is True                    # ausgeschaltet: Block verschwindet
    assert "weather" not in json.loads(cache.calendar_path().read_text())


@pytest.fixture
def client(tmp_path, monkeypatch, cache_dir):
    path = tmp_path / "config.yaml"
    path.write_text(yaml.dump({"registry": {"url": "http://r.test", "api_key": "k"}}))
    monkeypatch.setattr(webui, "_CONFIG_PATH", path)
    monkeypatch.setattr(webui, "_CMD_FILE", tmp_path / "cmd")
    done, runs = threading.Event(), []
    monkeypatch.setattr(webui.calendar_sync, "run_once", lambda c: (runs.append(c.weather.place), done.set(), False)[2])
    c = webui.app.test_client()
    c.path, c.runs, c.done = path, runs, done
    return c


GEO = {"results": [{"name": "Hamburg", "latitude": 53.5507, "longitude": 10.0007}]}


@respx.mock
def test_webui_geocodes_the_place_enables_and_syncs(client):
    respx.get(weather.GEOCODE).respond(json=GEO)
    r = client.post("/api/config/weather", json={"place": "hamburg", "enabled": True})
    assert r.status_code == 200
    saved = yaml.safe_load(client.path.read_text())["weather"]
    assert saved == {"enabled": True, "place": "Hamburg", "latitude": 53.551, "longitude": 10.001}
    assert client.done.wait(2) and client.runs == ["Hamburg"]


@respx.mock
def test_webui_rejects_unknown_place_and_enabling_without_place(client):
    respx.get(weather.GEOCODE).respond(json={})
    assert client.post("/api/config/weather", json={"place": "Nirgendwo"}).status_code == 400
    assert client.post("/api/config/weather", json={"enabled": True}).status_code == 400
    respx.get(weather.GEOCODE).mock(side_effect=httpx.ConnectError("x"))
    assert client.post("/api/config/weather", json={"place": "Berlin"}).status_code == 502
    assert "weather" not in yaml.safe_load(client.path.read_text()) or not yaml.safe_load(client.path.read_text())["weather"]["enabled"]


GEO_MANY = {"results": [
    {"name": "Hamburg", "admin1": "Hamburg", "country": "Deutschland", "latitude": 53.5507, "longitude": 10.0007},
    {"name": "Hamburg", "admin1": "New York", "country": "USA", "latitude": 42.7159, "longitude": -78.8295},
]}


@respx.mock
def test_search_returns_labelled_places_and_ignores_short_queries(client):
    route = respx.get(weather.GEOCODE).respond(json=GEO_MANY)
    r = client.get("/api/weather/search?q=hamb").get_json()
    assert [p["place"] for p in r] == ["Hamburg, Deutschland", "Hamburg, New York, USA"]
    assert r[1]["latitude"] == 42.716
    assert route.calls[0].request.url.params["count"] == "8"
    assert client.get("/api/weather/search?q=h").get_json() == [] and route.call_count == 1
    respx.get(weather.GEOCODE).mock(side_effect=httpx.ConnectError("x"))
    assert client.get("/api/weather/search?q=hamb").status_code == 502


def test_picked_place_is_saved_with_its_coordinates_without_a_lookup(client):
    r = client.post("/api/config/weather", json={"place": "Hamburg, New York, USA", "latitude": 42.716, "longitude": -78.83, "enabled": True})
    assert r.status_code == 200
    saved = yaml.safe_load(client.path.read_text())["weather"]
    assert saved == {"enabled": True, "place": "Hamburg, New York, USA", "latitude": 42.716, "longitude": -78.83}
    assert client.done.wait(2)
    assert client.post("/api/config/weather", json={"place": "X", "latitude": 99, "longitude": 0}).status_code == 400


@respx.mock
def test_search_puts_places_named_like_the_query_first():
    respx.get(weather.GEOCODE).respond(json={"results": [
        {"name": "Wejherowo", "country": "Polen", "latitude": 54.6, "longitude": 18.2},
        {"name": "Neustadt", "country": "Deutschland", "latitude": 51.4, "longitude": 10.4}]})
    assert [p["place"] for p in weather.search("neustadt")] == ["Neustadt, Deutschland", "Wejherowo, Polen"]
