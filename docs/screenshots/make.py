"""Renders the README screenshots with the frame's own code: demo calendars (en, de, fr) on free demo photos.

    cd frame && PYTHONPATH=src .venv/bin/python ../docs/screenshots/make.py <photo dir> <out dir>

The photo dir needs rainier_a/b/c, sunset_wide, palma and street (.jpg), see docs/screenshots/README.md.
"""
import sys
from datetime import date
from pathlib import Path

from framelink_frame import i18n
from framelink_frame.config import CalendarConfig
from framelink_frame.display import compose

TODAY = date(2026, 7, 18)   # a Saturday in the middle of the summer break
SIZE = (1600, 900)

# (kind, start, end, (en, de, fr))
E = [
    ("school_holiday", "2026-07-06", "2026-08-28", ("Summer break", "Sommerferien", "Vacances d'été")),
    ("appointment", "2026-07-18", None, ("Farmers market 9:00", "Wochenmarkt 9:00", "Marché 9:00")),
    ("appointment", "2026-07-19", None, ("Brunch with Jo 11:00", "Brunch mit Jo 11:00", "Brunch avec Jo 11:00")),
    ("appointment", "2026-07-20", None, ("Team standup 9:30", "Team-Meeting 9:30", "Réunion d'équipe 9:30")),
    ("birthday", "2026-07-21", None, ("Mia", "Mia", "Mia")),
    ("vacation", "2026-07-21", "2026-07-23", ("Jo on a business trip", "Jo auf Dienstreise", "Jo en déplacement")),
    ("appointment", "2026-07-22", None, ("Dentist 14:00", "Zahnarzt 14:00", "Dentiste 14:00")),
    ("appointment", "2026-07-22", None, ("Piano lesson 17:30", "Klavierstunde 17:30", "Cours de piano 17:30")),
    ("vacation", "2026-07-24", "2026-07-26", ("Camping with Sam", "Zelten mit Sam", "Camping avec Sam")),
    ("appointment", "2026-07-25", None, ("Concert 20:00", "Konzert 20:00", "Concert 20:00")),
    ("birthday", "2026-07-27", None, ("Dad", "Papa", "Papa")),
    ("vacation", "2026-07-27", "2026-08-02", ("Mia at summer camp", "Mia im Ferienlager", "Mia en colonie")),
    ("appointment", "2026-07-28", None, ("Parent meeting 18:00", "Elternabend 18:00", "Réunion parents 18:00")),
    ("observance", "2026-07-29", None, ("Full moon", "Vollmond", "Pleine lune")),
    ("appointment", "2026-07-30", None, ("Dinner with Alex 19:30", "Essen mit Alex 19:30", "Dîner avec Alex 19:30")),
    ("holiday", "2026-08-03", None, ("Bank holiday", "Feiertag", "Jour férié")),
    ("vacation", "2026-08-06", "2026-08-09", ("Family trip: Lisbon", "Familienreise: Lissabon", "Voyage en famille")),
]
WX = [("sun", "sunny", 27, 16, 0, 11), ("partly", "fair", 28, 17, 10, 14), ("cloud", "cloudy", 24, 16, 30, 19),
      ("rain", "rain", 20, 14, 80, 24), ("rain", "showers", 21, 14, 60, 18), ("partly", "cloudy", 23, 15, 20, 12),
      ("sun", "sunny", 26, 15, 0, 9)]


def calendar(lang: int) -> tuple[list, dict]:
    entries = [{"kind": k, "title": t[lang], "start": a, "end": b or a, "id": f"d{i}", "cal": "demo", "all_day": True,
                "time": None, "end_time": None, "color": None} for i, (k, a, b, t) in enumerate(E)]
    days = [{"date": f"2026-07-{18 + i}", "icon": ic, "text": tx, "hi": hi, "lo": lo, "rain": r, "wind": w}
            for i, (ic, tx, hi, lo, r, w) in enumerate(WX)]
    return entries, {"days": days}


def shot(photos: Path, out: Path, name: str, files: list[str], lang: str, idx: int, style: str, left: list[str], right: list[str]):
    entries, weather = calendar(idx)
    cal = CalendarConfig(enabled=True, style=style, edge="card", language=lang, horizon_weeks=4)
    img = compose.compose_slot([photos / f"{f}.jpg" for f in files], SIZE, cal, entries, TODAY, weather, False, (left, right))
    img.save(out / f"{name}.jpg", quality=86, optimize=True)
    print(name)


def main(photos: str, out: str) -> None:
    p, o = Path(photos), Path(out)
    o.mkdir(parents=True, exist_ok=True)
    d = i18n.date_long
    i18n.set_language("en")
    shot(p, o, "hero-en-glass-pair", ["rainier_a", "rainier_b"], "en", 0, "glass", ["Reflection Lake, Washington", d(date(2022, 10, 17))], ["Sam"])
    shot(p, o, "style-glass", ["sunset_wide"], "en", 0, "glass", ["Juan Griego, Venezuela", d(date(2024, 3, 2))], ["Mia"])
    shot(p, o, "style-dark", ["palma"], "en", 0, "dark", ["La Fajana, La Palma", d(date(2023, 9, 9))], ["Jo"])
    shot(p, o, "style-light", ["street"], "en", 0, "light", ["Aveiro, Portugal", d(date(2025, 5, 24))], ["Alex"])
    i18n.set_language("de")
    shot(p, o, "lang-de", ["rainier_c"], "de", 1, "glass", ["Mount Rainier, USA", d(date(2022, 10, 17))], ["Sam"])
    i18n.set_language("fr")
    shot(p, o, "lang-fr", ["palma"], "fr", 2, "glass", ["La Fajana, La Palma", d(date(2023, 9, 9))], ["Jo"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
