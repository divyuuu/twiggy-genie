"""ETA = preparation time + straight-line distance at a fixed speed, rounded up."""

import math

from app.core.config import settings

Point = tuple[float, float]
EARTH_RADIUS_KM = 6371


def distance_km(a: Point, b: Point) -> float:
    """Haversine distance between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def travel_minutes(km: float) -> float:
    return km / settings.travel_speed_kmph * 60


def eta_minutes(prep_minutes: int, travel: float) -> int:
    return math.ceil(prep_minutes + travel)
