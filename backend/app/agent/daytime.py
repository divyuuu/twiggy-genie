"""The part of the day in India, and cuisines that fit it. Only a hint for suggestions.

It never changes diet, allergens, price limits, the preview or the approval.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

# India has one time zone and no daylight saving. A name such as "Asia/Kolkata" would need time
# zone data, which Windows does not have.
INDIA = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class PartOfDay:
    name: str
    first_hour: int
    # The best one first. No cuisine is sold in every city, so each part has several. Genie may
    # name the first two in a question, so they are ones that most cities have.
    cuisines: tuple[str, ...]


PARTS = (
    PartOfDay("breakfast", 5, ("South Indian", "North Indian", "Healthy")),
    PartOfDay("lunch", 11, ("North Indian", "South Indian", "Biryani")),
    PartOfDay("snack", 16, ("Street Food", "South Indian", "Desserts")),
    PartOfDay("dinner", 19, ("North Indian", "Chinese", "Biryani", "South Indian")),
    PartOfDay("late night", 23, ("Chinese", "Desserts", "Biryani", "South Indian")),
)


def now() -> datetime:
    """Tests replace this."""
    return datetime.now(UTC)


def part_of_day() -> PartOfDay:
    hour = now().astimezone(INDIA).hour
    begun = [part for part in PARTS if part.first_hour <= hour]
    return begun[-1] if begun else PARTS[-1]  # Before 5 it is still late night.
