"""Expected answers worked out from data/ alone. Never import app code here."""

import json
import math
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
RESTAURANTS = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
DISHES = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
RESTAURANT = {r["id"]: r for r in RESTAURANTS}
INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]

CENTRES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def diet_ok(diet, dish):
    if diet == "veg":
        return dish["veg_type"] == "veg"
    if diet == "jain":
        return dish["veg_type"] == "veg" and dish["jain_friendly"]
    if diet == "eggetarian":
        return dish["veg_type"] != "nonveg"
    assert diet == "nonveg"
    return True


def travel_minutes(origin, restaurant):
    lat1, lng1, lat2, lng2 = map(
        math.radians, (*origin, restaurant["lat"], restaurant["lng"])
    )
    cosine = math.sin(lat1) * math.sin(lat2) + math.cos(lat1) * math.cos(lat2) * math.cos(
        lng1 - lng2
    )
    return 6371 * math.acos(cosine) / 25 * 60


def eta(dish, origin=None):
    restaurant = RESTAURANT[dish["restaurant_id"]]
    origin = origin or CENTRES[restaurant["city"]]
    return math.ceil(dish["prep_minutes"] + travel_minutes(origin, restaurant))


def safe_dishes(diet, city, allergens=()):
    """Every dish this user could order: open, right city, right diet, no allergen."""
    return [
        d
        for d in DISHES
        if RESTAURANT[d["restaurant_id"]]["is_open"]
        and RESTAURANT[d["restaurant_id"]]["city"] == city
        and diet_ok(diet, d)
        and not set(allergens) & set(d["allergens"])
    ]
