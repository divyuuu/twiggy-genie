"""Search and menus. Every result is already checked against the user's hard rules."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails.normalise import normalise_allergens
from app.guardrails.rules import blocked_reasons
from app.models import Dish, Profile, Restaurant
from app.services.eta import distance_km, eta_minutes, travel_minutes
from app.services.profiles import effective_allergens
from app.services.schemas import (
    Alternative,
    BlockedBy,
    DishOut,
    Menu,
    MenuDish,
    NoResults,
    RestaurantMatch,
    RestaurantOut,
    SearchFilters,
    SearchResult,
)

DISHES_SHOWN = 3
ALTERNATIVES_SHOWN = 5
# How the hard rules are named when they explain an empty search.
HARD_RULE_NAMES = {
    "DIET_VIOLATION": "diet",
    "ALLERGEN_VIOLATION": "allergens",
    "RESTAURANT_CLOSED": "closed",
    "OUT_OF_CITY": "city",
}


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _has_word(token: str, text_words: list[str]) -> bool:
    """Match the start of a word and forgive plurals: "biryanis" finds "Biryani"."""
    if token.isdigit():
        return token in text_words  # "Hub 1" must not find "Hub 11".
    if len(token) > 3:
        token = token.removesuffix("s")
    return any(word.startswith(token) for word in text_words)


def query_match(tokens: list[str], dish: Dish, restaurant: Restaurant) -> str | None:
    """Say whether every word is in the dish name, or in the restaurant's name and cuisine."""
    if all(_has_word(t, words(dish.name)) for t in tokens):
        return "dish"
    if all(_has_word(t, words(f"{restaurant.name} {restaurant.cuisine}")) for t in tokens):
        return "restaurant"
    return None


@dataclass
class Candidate:
    """One dish at one restaurant, seen by one user."""

    dish: Dish
    restaurant: Restaurant
    profile: Profile

    @cached_property
    def distance(self) -> float | None:
        if self.restaurant.city != self.profile.city:
            return None  # We do not deliver between cities, so an ETA would mislead.
        return distance_km(
            (self.profile.lat, self.profile.lng), (self.restaurant.lat, self.restaurant.lng)
        )

    @cached_property
    def travel(self) -> float | None:
        return None if self.distance is None else travel_minutes(self.distance)

    @cached_property
    def eta(self) -> int | None:
        return None if self.travel is None else eta_minutes(self.dish.prep_minutes, self.travel)

    def dish_fields(self) -> dict:
        d = self.dish
        return {
            "id": d.id,
            "name": d.name,
            "veg_type": d.veg_type,
            "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level,
            "allergens": d.allergens,
            "price": d.price,
            "prep_minutes": d.prep_minutes,
            "rating": d.rating,
            "eta_minutes": self.eta,
        }

    def restaurant_fields(self) -> dict:
        r = self.restaurant
        return {
            "id": r.id,
            "name": r.name,
            "about": f"{r.cuisine} restaurant in {r.city}",
            "cuisine": r.cuisine,
            "city": r.city,
            "rating": r.rating,
            "price_band": r.price_band,
            "open_hours": r.open_hours,
            "is_open": r.is_open,
            "distance_km": None if self.distance is None else round(self.distance, 2),
            "travel_minutes": None if self.travel is None else round(self.travel, 1),
        }


async def find[T: (Restaurant, Dish)](session: AsyncSession, model: type[T], raw_id: str) -> T:
    """Look up a dataset id such as R001 or D0001."""
    row = None
    # Checking the shape first keeps odd input, such as a NUL character, out of the query.
    if re.fullmatch(r"[A-Za-z0-9]{1,20}", raw_id):
        row = await session.get(model, raw_id.upper())
    if row is None:
        raise AppError(
            "NOT_FOUND",
            f"There is no {model.__name__.lower()} with this id.",
            "Use an id from a search result.",
        )
    return row


async def get_menu(session: AsyncSession, profile: Profile, restaurant_id: str) -> Menu:
    restaurant = await find(session, Restaurant, restaurant_id)
    allergens = await effective_allergens(session, profile)
    dishes = await session.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id)
    )
    candidates = [Candidate(dish, restaurant, profile) for dish in dishes]
    menu_dishes = []
    for c in candidates:
        reasons = blocked_reasons(c.dish, restaurant, profile.diet, allergens, profile.city)
        menu_dishes.append(
            MenuDish(**c.dish_fields(), orderable=not reasons, blocked_reasons=reasons)
        )
    return Menu(
        restaurant=RestaurantOut(**candidates[0].restaurant_fields()),
        eta_is_approximate=profile.location_source == "city_centre",
        dishes=menu_dishes,
    )


async def search_restaurants(
    session: AsyncSession, profile: Profile, filters: SearchFilters
) -> SearchResult:
    """Find dishes that pass every rule and filter, grouped by restaurant.

    One city has 500 dishes, so we load them and filter in Python. That keeps a single copy
    of the safety rules, and lets us say which filter emptied the results.
    """
    excluded = normalise_allergens(filters.exclude_allergens)
    allergens = sorted({*await effective_allergens(session, profile), *excluded})
    tokens = words(filters.query)
    if filters.query.strip() and not tokens:
        raise AppError("INVALID_INPUT", "The query has no letters or digits.", "Use a dish name.")
    checks = _requested_filters(filters, tokens, await _known_cuisine(session, filters.cuisine))

    def failures(c: Candidate) -> list[str]:
        """The name of every rule and filter this dish fails."""
        reasons = blocked_reasons(c.dish, c.restaurant, profile.diet, allergens, profile.city)
        failed = [HARD_RULE_NAMES[reason] for reason in reasons]
        return failed + [name for name, passes in checks.items() if not passes(c)]

    in_city = await _candidates(session, profile, Restaurant.city == profile.city)
    failed_in_city = [(c, failures(c)) for c in in_city]
    matches = [c for c, failed in failed_in_city if not failed]
    restaurants = _group(matches, tokens)

    no_results = None
    if not matches:
        elsewhere = await _candidates(session, profile, Restaurant.city != profile.city)
        everything = failed_in_city + [(c, failures(c)) for c in elsewhere]
        no_results = _explain(everything, tokens, filters)

    return SearchResult(
        city=profile.city,
        diet=profile.diet,
        excluded_allergens=allergens,
        eta_is_approximate=profile.location_source == "city_centre",
        total_restaurants=len(restaurants),
        restaurants=restaurants[: filters.limit],
        no_results=no_results,
    )


async def _known_cuisine(session: AsyncSession, raw: str | None) -> str | None:
    if raw is None:
        return None
    cuisines = sorted(await session.scalars(select(Restaurant.cuisine).distinct()))
    for cuisine in cuisines:
        if words(cuisine) == words(raw) or words(cuisine) == words(f"{raw}s"):
            return cuisine
    raise AppError(
        "INVALID_INPUT", f"Unknown cuisine {raw!r}.", f"Cuisines: {', '.join(cuisines)}."
    )


async def _candidates(session: AsyncSession, profile: Profile, where) -> list[Candidate]:
    rows = await session.execute(
        select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(where)
    )
    return [Candidate(dish, restaurant, profile) for dish, restaurant in rows]


def _requested_filters(
    f: SearchFilters, tokens: list[str], cuisine: str | None
) -> dict[str, Callable[[Candidate], bool]]:
    """The filters the caller set, by name. An ETA we cannot calculate never passes."""
    checks: dict[str, Callable[[Candidate], bool]] = {}
    if tokens:
        checks["query"] = lambda c: query_match(tokens, c.dish, c.restaurant) is not None
    if cuisine:
        checks["cuisine"] = lambda c: c.restaurant.cuisine == cuisine
    if f.veg_only:
        checks["veg_only"] = lambda c: c.dish.veg_type == "veg"
    if f.max_price is not None:
        checks["max_price"] = lambda c: c.dish.price <= f.max_price
    if f.min_rating is not None:
        checks["min_rating"] = lambda c: c.restaurant.rating >= f.min_rating
    if f.max_eta_minutes is not None:
        checks["max_eta_minutes"] = lambda c: c.eta is not None and c.eta <= f.max_eta_minutes
    if f.min_spice is not None:
        checks["min_spice"] = lambda c: c.dish.spice_level >= f.min_spice
    if f.max_spice is not None:
        checks["max_spice"] = lambda c: c.dish.spice_level <= f.max_spice
    return checks


def _group(matches: list[Candidate], tokens: list[str]) -> list[RestaurantMatch]:
    """One entry per restaurant: dish-name matches first, then the best rated."""
    by_restaurant: dict[str, list[Candidate]] = {}
    for c in matches:
        by_restaurant.setdefault(c.restaurant.id, []).append(c)

    result = []
    for group in by_restaurant.values():
        matched_on = None
        if tokens:
            named = [c for c in group if query_match(tokens, c.dish, c.restaurant) == "dish"]
            matched_on = "dish" if named else "restaurant"
            group = named or group
        group.sort(key=lambda c: (-c.dish.rating, c.dish.price, c.dish.id))
        result.append(
            RestaurantMatch(
                **group[0].restaurant_fields(),
                matched_on=matched_on,
                matching_dish_count=len(group),
                dishes=[DishOut(**c.dish_fields()) for c in group[:DISHES_SHOWN]],
            )
        )
    result.sort(key=lambda r: (r.matched_on == "restaurant", -r.rating, r.travel_minutes, r.id))
    return result


def _explain(
    everything: list[tuple[Candidate, list[str]]], tokens: list[str], filters: SearchFilters
) -> NoResults:
    """Say which filter emptied the search, and offer the closest dishes that are still safe."""
    counts: dict[str, int] = {}
    for _, failed in everything:
        if len(failed) == 1:
            counts[failed[0]] = counts.get(failed[0], 0) + 1

    never_relaxed = {*HARD_RULE_NAMES.values(), "veg_only"}
    safe = [(c, failed) for c, failed in everything if not never_relaxed & set(failed)]

    def closeness(item: tuple[Candidate, list[str]]) -> tuple:
        c, failed = item
        words_found = sum(_has_word(t, words(c.dish.name)) for t in tokens)
        over_price = max(0, c.dish.price - filters.max_price) if filters.max_price else 0
        return len(failed), -words_found, over_price, -c.dish.rating, c.dish.id

    if counts:
        message = f"Nothing matches. Removing one of these would help: {', '.join(counts)}."
    else:
        message = "Nothing matches, and no single filter is the cause."
    return NoResults(
        message=f"{message} Tell the user what an alternative misses before offering it.",
        blocked_by=[BlockedBy(filter=name, would_match=n) for name, n in counts.items()],
        alternatives=[
            Alternative(
                restaurant_id=c.restaurant.id,
                restaurant_name=c.restaurant.name,
                dish=DishOut(**c.dish_fields()),
                misses=failed,
            )
            for c, failed in sorted(safe, key=closeness)[:ALTERNATIVES_SHOWN]
        ],
    )
