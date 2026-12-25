"""The hard rules on who may order what. No approval can override them."""

from collections.abc import Collection

from app.core.errors import AppError
from app.models import Dish, Restaurant


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and jain_friendly
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return veg_type in ("veg", "egg", "nonveg")
    return False  # An unknown diet allows nothing.


def blocked_reasons(
    dish: Dish, restaurant: Restaurant, diet: str, allergens: Collection[str], city: str
) -> list[str]:
    """Every hard rule this dish breaks for this user. Empty means it can be ordered."""
    reasons = []
    if not diet_allows(diet, dish.veg_type, dish.jain_friendly):
        reasons.append("DIET_VIOLATION")
    if set(dish.allergens) & set(allergens):
        reasons.append("ALLERGEN_VIOLATION")
    if not restaurant.is_open:
        reasons.append("RESTAURANT_CLOSED")
    if restaurant.city != city:
        reasons.append("OUT_OF_CITY")
    return reasons


def require_orderable(
    dishes: Collection[tuple[Dish, Restaurant]],
    diet: str,
    allergens: Collection[str],
    city: str,
) -> None:
    """Raise if any dish breaks a hard rule. The message lists every problem."""
    problems: list[tuple[str, str]] = []
    for dish, restaurant in dishes:
        found = ", ".join(sorted(set(dish.allergens) & set(allergens)))
        messages = {
            "DIET_VIOLATION": f"{dish.name} ({dish.id}) does not fit a {diet} diet.",
            "ALLERGEN_VIOLATION": f"{dish.name} ({dish.id}) contains {found}, "
            "which this user must avoid.",
            "RESTAURANT_CLOSED": f"{restaurant.name} is closed and cannot take orders.",
            "OUT_OF_CITY": f"{restaurant.name} is in {restaurant.city}, "
            f"but this user's address is in {city}.",
        }
        for reason in blocked_reasons(dish, restaurant, diet, allergens, city):
            problems.append((reason, messages[reason]))
    if problems:
        raise AppError(
            problems[0][0],
            " ".join(dict.fromkeys(message for _, message in problems)),
            "No approval can override this. Tell the user and offer another dish.",
        )
