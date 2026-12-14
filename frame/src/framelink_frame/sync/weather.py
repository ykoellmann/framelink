"""Weather from Open-Meteo (free, no key; data CC BY 4.0, non-commercial use). Daily forecast for the sidebar."""
from __future__ import annotations

import httpx

FORECAST = "https://api.open-meteo.com/v1/forecast"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"

# WMO weather code -> (icon, text key of i18n.WORDS); the first matching range wins
_WMO = [
    (0, "sun", "sunny"), (1, "partly", "fair"), (2, "partly", "cloudy"), (3, "cloud", "overcast"),
    (48, "fog", "fog"), (55, "rain", "drizzle"), (57, "rain", "freezing_rain"), (65, "rain", "rain"),
    (67, "rain", "freezing_rain"), (77, "snow", "snow"), (82, "rain", "showers"), (86, "snow", "snow_showers"),
    (99, "storm", "thunder"),
]


def describe(code: int) -> tuple[str, str]:
    for upto, icon, text in _WMO:
        if code <= upto:
            return icon, text
    return "cloud", "overcast"


def _get(url: str, **params) -> dict:
    r = httpx.get(url, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def search(name: str, count: int = 8) -> list[dict]:
    """Places matching `name` (best first): [{place: "Name, Region, Land", latitude, longitude}]."""
    res = _get(GEOCODE, name=name, count=count, language="de", format="json").get("results") or []
    res.sort(key=lambda p: not p["name"].lower().startswith(name.strip().lower()))   # a place called like the query first, alternative names after
    return [{"place": ", ".join(dict.fromkeys(filter(None, (p["name"], p.get("admin1"), p.get("country"))))),
             "latitude": round(p["latitude"], 3), "longitude": round(p["longitude"], 3)} for p in res]


def geocode(name: str) -> dict | None:
    """First place matching `name`: {place, latitude, longitude}; None if there is none."""
    hits = search(name, 1)
    return hits[0] if hits else None


def fetch_days(lat: float, lon: float, tz: str) -> list[dict]:
    """Today plus six days: [{date, icon, text, hi, lo, rain (%), wind (km/h)}]."""
    d = _get(FORECAST, latitude=lat, longitude=lon, timezone=tz, forecast_days=7, wind_speed_unit="kmh",
             daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max")["daily"]
    out = []
    for i, day in enumerate(d["time"]):
        icon, text = describe(int(d["weather_code"][i] or 0))
        rain, wind = d["precipitation_probability_max"][i], d["wind_speed_10m_max"][i]
        out.append({"date": day, "icon": icon, "text": text, "hi": round(d["temperature_2m_max"][i]),
                    "lo": round(d["temperature_2m_min"][i]), "rain": None if rain is None else round(rain),
                    "wind": None if wind is None else round(wind)})
    return out
