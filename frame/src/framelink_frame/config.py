"""
Frame configuration — loaded from config.yaml (path via FRAMELINK_CONFIG env var,
default: /etc/framelink/config.yaml).

Every field has a sane default so the frame boots with minimal config.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, model_validator, field_validator


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------

class RegistryConfig(BaseModel):
    url: str = "http://localhost:8000"
    api_key: str = "changeme"
    # database_url lives only on the registry side


class OverlayFieldsConfig(BaseModel):
    album_name: bool = True
    owner: bool = True
    date: bool = True
    location: bool = True


class OverlayConfig(BaseModel):
    enabled: bool = True
    fields: OverlayFieldsConfig = Field(default_factory=OverlayFieldsConfig)
    position: Literal["bottom", "top"] = "bottom"
    opacity: float = 0.6
    clock: bool = False   # time as a pill in the top right corner of the photo area


class TransitionConfig(BaseModel):
    style: Literal["fade", "cut"] = "fade"
    duration_ms: int = 1000


class RotationConfig(BaseModel):
    interval_minutes: float = 30
    order: Literal["random", "chronological", "album_grouped"] = "random"


class LayoutConfig(BaseModel):
    portrait_pairing: bool = True
    portrait_pair_preference: Literal[
        "same_album_same_day", "same_album", "any"
    ] = "same_album_same_day"
    fill_mode: Literal["blurred", "black"] = "blurred"
    # Portraits taken this many seconds apart or less count as the same scene and are not shown side by side
    # (this beats the same-day preference). 0 = off.
    pair_same_scene_seconds: int = Field(15, ge=0)


WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")   # index = datetime.weekday()
_HHMM = r"^(([01]?\d|2[0-3]):[0-5]\d|24:00)$"


class ActivePeriod(BaseModel):
    start: str = Field("08:00", pattern=_HHMM)
    end: str = Field("22:00", pattern=_HHMM)   # earlier than start = runs over midnight
    # Days on which the period starts; over midnight it continues into the next day
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(
        default_factory=lambda: list(WEEKDAYS)
    )


class ScheduleConfig(BaseModel):
    active_periods: list[ActivePeriod] = Field(
        default_factory=lambda: [ActivePeriod()]
    )
    # Within a period, switching the TV off with its remote brings the frame back (HDMI-CEC)
    return_after_tv_off: bool = False


class PresenceConfig(BaseModel):
    """Screen off while none of these phones is in the router's WLAN (FritzBox, TR-064). The schedule stays the limit."""
    enabled: bool = False
    router: str = Field("fritz.box", pattern=r"^[A-Za-z0-9.-]+$")
    user: str = ""
    password: str = ""
    macs: list[Annotated[str, Field(pattern=r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")]] = Field(default_factory=list)
    away_minutes: int = Field(15, ge=1)

    @field_validator("macs", mode="before")
    @classmethod
    def _normalise(cls, v):
        return [str(m).strip().upper().replace("-", ":") for m in v if str(m).strip()] if isinstance(v, list) else v


def _iso_date(v: str | None) -> str | None:
    if v:
        date.fromisoformat(v)   # a pattern alone lets 2026-02-30 through
    return v


class EffectRule(BaseModel):
    """When an effect runs: a day or a period, repeated once, yearly, monthly or weekly, optionally within a time of day."""
    effect: Literal["confetti", "petals", "snow"] = "confetti"
    name: str = Field("", max_length=60)
    repeat: Literal["once", "yearly", "monthly", "weekly"] = "yearly"
    # First and last day. Yearly counts month and day only, monthly only the day; no end = one day.
    # Weekly needs neither: it runs on `days`.
    start: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
    end: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(default_factory=list)
    time_start: str | None = Field(None, pattern=_HHMM)   # both or none; earlier end = over midnight
    time_end: str | None = Field(None, pattern=_HHMM)
    year: int | None = Field(None, ge=1900, le=2200)   # yearly rose petals: first year, "30 years married"

    @model_validator(mode="after")
    def _check(self):
        _iso_date(self.start), _iso_date(self.end)
        if self.repeat == "weekly":
            if not self.days:
                raise ValueError("weekly needs days")
        elif not self.start:
            raise ValueError("start is missing")
        elif self.repeat == "once" and self.end and self.end < self.start:
            raise ValueError("end before start")
        if bool(self.time_start) != bool(self.time_end):
            raise ValueError("time needs start and end")
        return self


DECEMBER_SNOW = {"effect": "snow", "name": "Dezember", "repeat": "yearly", "start": "2000-12-01", "end": "2000-12-31"}


class EffectsConfig(BaseModel):
    mode: Literal["off", "auto", "snow", "confetti", "petals"] = "off"   # auto = by rules; the others run always
    rules: list[EffectRule] = Field(default_factory=lambda: [EffectRule(**DECEMBER_SNOW)])

    @model_validator(mode="before")
    @classmethod
    def _occasions(cls, data):
        """Frames of v1.2.0 stored `occasions` (a day each year, plus snow in December): they become rules."""
        if isinstance(data, dict) and "occasions" in data and "rules" not in data:
            data = {**data, "rules": [DECEMBER_SNOW, *({"name": o.get("name", ""), "effect": o.get("effect", "confetti"),
                    "repeat": "yearly", "start": f"2000-{o.get('date')}", "year": o.get("year")}
                    for o in data["occasions"])]}
        return data

    @field_validator("mode", mode="before")
    @classmethod
    def _yaml_off(cls, v):
        return "off" if v is False else v   # `mode: off` without quotes is a boolean in YAML


class DateFilterConfig(BaseModel):
    mode: Literal["all", "recent", "seasonal"] = "all"
    recent_years: int | None = None
    seasonal: "SeasonalConfig" = Field(default_factory=lambda: SeasonalConfig())


class SeasonalConfig(BaseModel):
    enabled: bool = False
    weight: float = 0.7       # how much out-of-season photos are down-weighted
    window_months: int = 2    # half-window around today's day-of-year (in months)
    transition_days: int = 5  # soft transition zone at window edges


class FiltersConfig(BaseModel):
    date_range: DateFilterConfig = Field(default_factory=DateFilterConfig)
    excluded_photos: list[str] = Field(default_factory=list)   # iCloud photo GUIDs
    excluded_albums: list[str] = Field(default_factory=list)   # iCloud album tokens
    # album token -> percent of the pictures shown; albums without an entry share the rest by photo count
    album_shares: dict[str, Annotated[int, Field(ge=1, le=100)]] = Field(default_factory=dict)
    # Percent of the pictures that show people (None = off). Applied inside each album that has such photos.
    people_share: int | None = Field(None, ge=0, le=100)
    # A photo shows people if its largest face covers at least this share of the picture (the registry measures it)
    people_min_face_area: float = Field(0.02, gt=0, le=1)


class SyncConfig(BaseModel):
    auto: bool = True
    interval_minutes: int | None = None  # None = auto-calculated (120 min)
    cache_dir: Path = Path("/var/lib/framelink/cache")


class GeocodingConfig(BaseModel):
    enabled: bool = True
    user_agent: str = "framelink/0.1"
    language: str = "de"   # language of place names, e.g. "Rom, Italien"


class CalendarConfig(BaseModel):
    enabled: bool = False   # False = full-screen photos as before
    ids: list[str] = Field(default_factory=list)   # registry calendar ids shown on this frame (opt-in)
    timezone: str = "Europe/Berlin"   # decides what "today" is; keep equal to the registry's FRAMELINK_TIMEZONE
    style: Literal["dark", "glass", "light"] = "dark"
    horizon_weeks: int = Field(4, ge=2, le=4)   # at most this many weeks; fewer if they do not fit
    multi_line: bool = True
    language: str = "de"   # day / month names, dates and weather words: de en fr es it nl (other Babel locales: English words)
    countdown: bool = False   # "in N T." at the row end for days with events beyond the weather forecast
    edge: Literal["hard", "soft", "softer", "mirror", "card"] = "softer"


class WeatherConfig(BaseModel):
    enabled: bool = False
    place: str = ""                      # shown in the web UI; the coordinates below are what counts
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)

    @property
    def active(self) -> bool:
        return self.enabled and self.latitude is not None and self.longitude is not None


# ---------------------------------------------------------------------------
# Root config
# ---------------------------------------------------------------------------

class Config(BaseModel):
    registry: RegistryConfig = Field(default_factory=RegistryConfig)
    overlay: OverlayConfig = Field(default_factory=OverlayConfig)
    transition: TransitionConfig = Field(default_factory=TransitionConfig)
    effects: EffectsConfig = Field(default_factory=EffectsConfig)
    rotation: RotationConfig = Field(default_factory=RotationConfig)
    layout: LayoutConfig = Field(default_factory=LayoutConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    filters: FiltersConfig = Field(default_factory=FiltersConfig)
    sync: SyncConfig = Field(default_factory=SyncConfig)
    geocoding: GeocodingConfig = Field(default_factory=GeocodingConfig)
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    weather: WeatherConfig = Field(default_factory=WeatherConfig)
    presence: PresenceConfig = Field(default_factory=PresenceConfig)

    @model_validator(mode="after")
    def compute_sync_interval(self) -> "Config":
        """Set sync interval to 120 min when auto mode is on and no manual value."""
        if self.sync.auto and self.sync.interval_minutes is None:
            self.sync.interval_minutes = 120
        return self


def _period_minutes(p: ActivePeriod) -> int:
    sh, sm = map(int, p.start.split(":"))
    eh, em = map(int, p.end.split(":"))
    return max(0, (eh * 60 + em) - (sh * 60 + sm))


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

_DEFAULT_PATH = Path("/etc/framelink/config.yaml")


def load_config(path: Path | None = None) -> Config:
    cfg_path = path or Path(os.environ.get("FRAMELINK_CONFIG", str(_DEFAULT_PATH)))
    if cfg_path.exists():
        raw = yaml.safe_load(cfg_path.read_text()) or {}
    else:
        raw = {}
    return Config.model_validate(raw)


# Module-level singleton — re-load by calling load_config() with an explicit path
config: Config = load_config()
