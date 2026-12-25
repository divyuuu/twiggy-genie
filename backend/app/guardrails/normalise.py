"""Turn what people and AI clients type into the exact values the rules use.

Anything we do not recognise is an error. Guessing could hide an allergy.
"""

import re

from app.core.cities import CITY_CENTRES
from app.core.config import settings
from app.core.errors import AppError

DIETS = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "nonveg": "nonveg",
    "nonvegetarian": "nonveg",
}

CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "newdelhi": "Delhi",
    "madras": "Chennai",
} | {city.lower(): city for city in CITY_CENTRES}

ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")

ALLERGEN_ALIASES = {
    "groundnut": ["peanut"],
    "milk": ["dairy"],
    "lactose": ["dairy"],
    "wheat": ["gluten"],
    "soya": ["soy"],
    "prawn": ["shellfish"],
    "shrimp": ["shellfish"],
    "crab": ["shellfish"],
    "treenut": ["tree_nut"],
    # "Nuts" could mean either kind, so block both.
    "nut": ["peanut", "tree_nut"],
} | {allergen: [allergen] for allergen in ALLERGENS if allergen != "tree_nut"}


def _key(text: str) -> str:
    """Lower case without spaces, hyphens or underscores: "Non-Veg" becomes "nonveg"."""
    return re.sub(r"[\s_-]+", "", text.lower())


def normalise_diet(raw: str) -> str:
    diet = DIETS.get(_key(raw))
    if diet is None:
        raise AppError(
            "INVALID_INPUT", f"Unknown diet {raw!r}.", "Use veg, jain, eggetarian or nonveg."
        )
    return diet


def normalise_city(raw: str | None) -> str:
    if raw is None or not raw.strip():
        return settings.default_city
    city = CITY_ALIASES.get(_key(raw))
    if city is None:
        raise AppError(
            "INVALID_INPUT", f"We do not deliver in {raw!r}.", f"Cities: {', '.join(CITY_CENTRES)}."
        )
    return city


def _allergen_names(item: str) -> list[str]:
    """Our own names for one allergen. Empty if our data does not track it."""
    key = _key(item)
    return ALLERGEN_ALIASES.get(key) or ALLERGEN_ALIASES.get(key.removesuffix("s")) or []


def tracked_allergens(raw: list[str]) -> list[str]:
    """Our own allergen names, sorted and without duplicates. Skips what we do not track.

    Only for saving what we can. The caller must still report the rest with normalise_allergens.
    """
    return sorted({name for item in raw for name in _allergen_names(item)})


def normalise_allergens(raw: list[str]) -> list[str]:
    """Like tracked_allergens, but an allergen we do not track is an error."""
    for item in raw:
        if not _allergen_names(item):
            raise AppError(
                "UNKNOWN_ALLERGEN",
                f"Our data does not track {item!r} as an allergen, "
                "so we cannot promise that any dish is free of it.",
                f"Allergens we track: {', '.join(ALLERGENS)}. Tell the user. Do not ignore this.",
            )
    return tracked_allergens(raw)
