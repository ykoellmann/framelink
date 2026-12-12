"""Weather from Open-Meteo (free, no key; data CC BY 4.0, non-commercial use). Daily forecast for the sidebar."""
from __future__ import annotations

import httpx

FORECAST = "https://api.open-meteo.com/v1/forecast"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"

# WMO weather code -> (icon, German text); the first matching range wins
_WMO = [
    (0, "sun", "Sonnig"), (1, "partly", "Heiter"), (2, "partly", "Wolkig"), (3, "cloud", "Bedeckt"),
    (48, "fog", "Nebel"), (55, "rain", "Nieselregen"), (57, "rain", "Eisregen"), (65, "rain", "Regen"),
    (67, "rain", "Eisregen"), (77, "snow", "Schnee"), (82, "rain", "Schauer"), (86, "snow", "Schneeschauer"),
    (99, "storm", "Gewitter"),
]


def describe(code: int) -> tuple[str, str]:
    for upto, icon, text in _WMO:
        if code <= upto:
            return icon, text
    return "cloud", "Bedeckt"


def _get(url: str, **params) -> dict:
    r = httpx.get(url, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def geocode(name: str) -> dict | None:
    """First place matching `name`: {place, latitude, longitude}; None if there is none."""
    res = _get(GEOCODE, name=name, count=1, language="de", format="json").get("results") or []
    if not res:
        return None
    p = res[0]
    return {"place": p["name"], "latitude": round(p["latitude"], 3), "longitude": round(p["longitude"], 3)}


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
