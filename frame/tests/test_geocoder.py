import json

import httpx
import pytest
import respx

from framelink_frame.display import geocoder

NOMINATIM = "https://nominatim.openstreetmap.org/reverse"


@pytest.fixture(autouse=True)
def fresh_geocoder(monkeypatch, tmp_path):
    monkeypatch.setattr(geocoder, "_CACHE_FILE", tmp_path / "geo.json")
    monkeypatch.setattr(geocoder, "_CACHE", {})
    monkeypatch.setattr(geocoder, "_CACHE_LOADED", False)
    monkeypatch.setattr(geocoder, "_LAST_REQUEST", [0.0])


@respx.mock
def test_place_is_city_and_country_in_the_configured_language(tmp_path):
    route = respx.get(NOMINATIM).mock(return_value=httpx.Response(
        200, json={"address": {"city": "Rom", "country": "Italien", "country_code": "it"}}))

    assert geocoder.reverse_geocode(41.8893, 12.4951) == "Rom, Italien"
    assert route.calls[0].request.url.params["accept-language"] == "de"

    # second lookup of the same ~1 km cell comes from the cache, and the cache is on disk
    assert geocoder.reverse_geocode(41.8895, 12.4953) == "Rom, Italien"
    assert route.call_count == 1
    assert list(json.loads((tmp_path / "geo.json").read_text()).values()) == ["Rom, Italien"]


@respx.mock
def test_country_code_is_the_fallback_and_language_is_configurable(monkeypatch):
    monkeypatch.setattr(geocoder.config.geocoding, "language", "en")
    route = respx.get(NOMINATIM).mock(return_value=httpx.Response(
        200, json={"address": {"town": "Rome", "country_code": "it"}}))

    assert geocoder.reverse_geocode(41.9, 12.5) == "Rome, IT"
    assert route.calls[0].request.url.params["accept-language"] == "en"
