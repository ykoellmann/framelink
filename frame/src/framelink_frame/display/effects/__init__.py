"""
Effects drawn on top of the picture (see screen.Screen).

A new effect is a subclass of base.Effect (step and draw, `changed` for picture changes), registered in EFFECTS.
`active` decides which one runs and when.
"""
from __future__ import annotations

from datetime import date

from .confetti import Confetti
from .petals import Petals
from .snow import Snow

EFFECTS = {"snow": Snow, "confetti": Confetti, "petals": Petals}


def active(config, today: date) -> tuple[str | None, int | None]:
    """
    (effect to show, years married) for an EffectsConfig. Mode "auto": the occasion of today, otherwise snow in
    December. The years are set on a wedding day (rose petals with a year) while the petals are shown.
    """
    occasion = next((o for o in config.occasions if o.date == f"{today:%m-%d}"), None)
    if config.mode == "auto":
        name = occasion.effect if occasion else "snow" if today.month == 12 else None
    else:
        name = config.mode if config.mode in EFFECTS else None
    married = occasion and occasion.effect == name == "petals" and occasion.year and today.year > occasion.year
    return name, today.year - occasion.year if married else None
