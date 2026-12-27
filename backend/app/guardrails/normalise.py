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

# Everyday words for each allergen, without spaces and in the singular. Only words that always
# mean this allergen. "Seafood" and "coconut" are not here: they include things we do not track.
# The Hindi ones are in HINDI_WORDS below.
ALLERGEN_WORDS = {
    "dairy": "butter buttermilk casein cheese cream curd dairy dairyproduct ghee lactose milk "
    "milkproduct paneer whey yoghurt yogurt",
    "egg": "egg eggwhite eggyolk",
    "gluten": "atta barley celiac celiacdisease coeliac coeliacdisease gluten maida rava rye "
    "semolina sooji suji wheat",
    "peanut": "groundnut peanut",
    "shellfish": "clam crab lobster mussel oyster prawn shellfish shrimp",
    "soy": "soy soya soyabean soybean tofu",
    "tree_nut": "almond brazilnut cashew cashewnut hazelnut macadamia pecan pistachio treenut "
    "walnut",
}
HINDI_WORDS = {
    "dairy": "doodh dahi makkhan malai दूध दही मक्खन मलाई पनीर घी",
    "egg": "anda ande अंडा अंडे",
    "gluten": "gehu gehun गेहूं गेहूँ मैदा",
    "peanut": "moongfali mungfali moongphali mungphali मूंगफली मूँगफली",
    "shellfish": "jhinga jhinge झींगा झींगे",
    "soy": "सोया",
    "tree_nut": "kaju badam akhrot pista काजू बादाम अखरोट पिस्ता",
}
ALLERGEN_ALIASES = {
    word: [allergen]
    for table in (ALLERGEN_WORDS, HINDI_WORDS)
    for allergen, words in table.items()
    for word in words.split()
}
ALLERGEN_ALIASES["nut"] = ["peanut", "tree_nut"]  # Could mean either kind, so block both.
# What people say around the allergen: "allergic to nuts", "lactose intolerant", "gluten-free".
HEALTH_WORDS = re.compile(
    r"^allergicto|(allergy|allergies|allergic|intolerance|intolerant|sensitivity|sensitive|free)$"
)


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
    key = HEALTH_WORDS.sub("", _key(item))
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
