"""Display language: day and month names and dates come from Babel (any language it knows), the few words of our own
(weather conditions, week label, countdown) from the tables below; a language without a table falls back to English."""
from __future__ import annotations

import functools
from datetime import date

from babel import Locale
from babel.dates import format_date, get_day_names, get_month_names

WORDS = {
    "de": {"married_one": "1 Jahr verheiratet", "married": "{n} Jahre verheiratet",
           "week": "KW", "in_days": "in {n} T.", "sunny": "Sonnig", "fair": "Heiter", "cloudy": "Wolkig", "overcast": "Bedeckt",
           "fog": "Nebel", "drizzle": "Nieselregen", "freezing_rain": "Eisregen", "rain": "Regen", "snow": "Schnee",
           "showers": "Schauer", "snow_showers": "Schneeschauer", "thunder": "Gewitter"},
    "en": {"married_one": "1 year married", "married": "{n} years married",
           "week": "Wk", "in_days": "in {n} d", "sunny": "Sunny", "fair": "Fair", "cloudy": "Cloudy", "overcast": "Overcast",
           "fog": "Fog", "drizzle": "Drizzle", "freezing_rain": "Freezing rain", "rain": "Rain", "snow": "Snow",
           "showers": "Showers", "snow_showers": "Snow showers", "thunder": "Thunderstorm"},
    "fr": {"married_one": "1 an de mariage", "married": "{n} ans de mariage",
           "week": "Sem", "in_days": "dans {n} j", "sunny": "Ensoleillé", "fair": "Éclaircies", "cloudy": "Nuageux",
           "overcast": "Couvert", "fog": "Brouillard", "drizzle": "Bruine", "freezing_rain": "Pluie verglaçante",
           "rain": "Pluie", "snow": "Neige", "showers": "Averses", "snow_showers": "Averses de neige", "thunder": "Orage"},
    "es": {"married_one": "1 año de casados", "married": "{n} años de casados",
           "week": "Sem", "in_days": "en {n} d", "sunny": "Soleado", "fair": "Poco nuboso", "cloudy": "Nublado",
           "overcast": "Cubierto", "fog": "Niebla", "drizzle": "Llovizna", "freezing_rain": "Lluvia helada",
           "rain": "Lluvia", "snow": "Nieve", "showers": "Chubascos", "snow_showers": "Chubascos de nieve", "thunder": "Tormenta"},
    "it": {"married_one": "1 anno di matrimonio", "married": "{n} anni di matrimonio",
           "week": "Sett", "in_days": "tra {n} g", "sunny": "Soleggiato", "fair": "Poco nuvoloso", "cloudy": "Nuvoloso",
           "overcast": "Coperto", "fog": "Nebbia", "drizzle": "Pioviggine", "freezing_rain": "Pioggia gelata",
           "rain": "Pioggia", "snow": "Neve", "showers": "Rovesci", "snow_showers": "Rovesci di neve", "thunder": "Temporale"},
    "nl": {"married_one": "1 jaar getrouwd", "married": "{n} jaar getrouwd",
           "week": "Wk", "in_days": "over {n} d", "sunny": "Zonnig", "fair": "Opklaringen", "cloudy": "Wisselend bewolkt",
           "overcast": "Bewolkt", "fog": "Mist", "drizzle": "Motregen", "freezing_rain": "IJzel", "rain": "Regen",
           "snow": "Sneeuw", "showers": "Buien", "snow_showers": "Sneeuwbuien", "thunder": "Onweer"},
}
LANGUAGES = {"de": "Deutsch", "en": "English", "fr": "Français", "es": "Español", "it": "Italiano", "nl": "Nederlands"}

_lang = "de"


def set_language(code: str) -> None:
    global _lang
    _lang = code if code in WORDS else "en"


@functools.lru_cache(maxsize=None)
def _locale(code: str) -> Locale:
    return Locale.parse(code)


def word(key: str, **kw) -> str:
    """Our own words; an unknown key (e.g. German text stored by an older version) comes back unchanged."""
    text = WORDS.get(_lang, WORDS["en"]).get(key)
    return text.format(**kw) if text else key


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


@functools.lru_cache(maxsize=None)
def _names(code: str) -> tuple[list[str], list[str], list[str]]:
    loc = _locale(code)
    days = get_day_names("abbreviated", locale=loc)
    short = [_cap(days[i].rstrip(".")[:2]) for i in range(7)]          # Mo Tu We ... (Monday first)
    long_days = [_cap(get_day_names("wide", locale=loc)[i]) for i in range(7)]
    months = get_month_names("wide", locale=loc)
    return short, long_days, [_cap(months[m]) for m in range(1, 13)]


def dow(weekday: int) -> str:
    return _names(_lang)[0][weekday]


def dow_long(weekday: int) -> str:
    return _names(_lang)[1][weekday]


def month_long(month: int) -> str:
    return _names(_lang)[2][month - 1]


def date_long(d: date) -> str:
    """14. Juli 2024 / July 14, 2024."""
    return format_date(d, "long", locale=_locale(_lang))
