"""
Effects drawn on top of the picture (see screen.Screen).

A new effect is a subclass of base.Effect (step and draw, `changed` for picture changes), registered in EFFECTS
and in effect_rules.NAMES and the config. `active` decides which one runs and when.
"""
from __future__ import annotations

from ...effect_rules import active  # noqa: F401
from .confetti import Confetti
from .petals import Petals
from .snow import Snow

EFFECTS = {"snow": Snow, "confetti": Confetti, "petals": Petals}
