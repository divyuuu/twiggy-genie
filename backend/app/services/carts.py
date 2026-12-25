"""The cart: one per user, one restaurant at a time.

Every change checks the hard rules and raises the cart's version, which makes any earlier
confirmation useless.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails.normalise import normalise_allergens, tracked_allergens
from app.guardrails.rules import blocked_reasons, require_orderable
from app.models import Cart, CartItem, Dish, Profile, Restaurant
from app.services.catalogue import Candidate, find, search_restaurants
from app.services.profiles import lock_profile
from app.services.schemas import (
    MAX_QUANTITY,
    AddToCart,
    CartItemOut,
    CartOut,
    Eta,
    RestaurantRef,
    SearchFilters,
    SearchResult,
    UpdateCartItem,
)


@dataclass
class LoadedCart:
    """A cart with its dishes, as this user sees it now."""

    cart: Cart
    lines: list[tuple[Candidate, int]]  # Each dish and its quantity.
    profile: Profile

    @property
    def allergens(self) -> set[str]:
        return {*self.profile.allergens, *self.cart.extra_allergens}

    @property
    def allergens_by_source(self) -> dict[str, list[str]]:
        return {"profile": self.profile.allergens, "chat": self.cart.extra_allergens}

    @property
    def quantities(self) -> dict[str, int]:
        return {line.dish.id: quantity for line, quantity in self.lines}

    @property
    def total(self) -> int:
        return sum(line.dish.price * quantity for line, quantity in self.lines)

    @property
    def eta(self) -> Eta | None:
        """The slowest dish decides. None for an empty cart or a restaurant in another city."""
        if not self.lines:
            return None
        slowest = max((line for line, _ in self.lines), key=lambda line: line.dish.prep_minutes)
        if slowest.eta is None:
            return None
        return Eta(
            prep_minutes=slowest.dish.prep_minutes,
            distance_km=round(slowest.distance, 2),
            travel_minutes=round(slowest.travel, 1),
            eta_minutes=slowest.eta,
            is_approximate=self.profile.location_source == "city_centre",
        )

    @property
    def dishes(self) -> list[tuple[Dish, Restaurant]]:
        return [(line.dish, line.restaurant) for line, _ in self.lines]

    def require_orderable(self, dishes: list[tuple[Dish, Restaurant]]) -> None:
        """The hard rules, for the dishes in the cart or for one about to be added."""
        require_orderable(
            dishes, self.profile.diet, self.allergens_by_source, self.profile.city
        )

    def describe(self) -> CartOut:
        restaurant = self.lines[0][0].restaurant if self.lines else None
        items = []
        for line, quantity in self.lines:
            dish = line.dish
            items.append(
                CartItemOut(
                    dish_id=dish.id,
                    name=dish.name,
                    unit_price=dish.price,
                    quantity=quantity,
                    line_total=dish.price * quantity,
                    veg_type=dish.veg_type,
                    spice_level=dish.spice_level,
                    allergens=dish.allergens,
                    blocked_reasons=blocked_reasons(
                        dish,
                        line.restaurant,
                        self.profile.diet,
                        self.allergens,
                        self.profile.city,
                    ),
                )
            )
        return CartOut(
            restaurant=RestaurantRef(id=restaurant.id, name=restaurant.name)
            if restaurant
            else None,
            items=items,
            total=self.total,
            extra_allergens=self.cart.extra_allergens,
            max_total=self.cart.max_total,
            eta=self.eta,
        )


async def load_cart(session: AsyncSession, profile: Profile) -> LoadedCart:
    """Read the cart from the database. Someone without one gets an empty, unsaved cart."""
    # populate_existing: never reuse a row this session read before it had the lock.
    fresh = {"populate_existing": True}
    cart = await session.scalar(
        select(Cart).where(Cart.user_id == profile.user_id).execution_options(**fresh)
    )
    if cart is None:
        cart = Cart(id=uuid.uuid4(), user_id=profile.user_id, extra_allergens=[], version=0)
        return LoadedCart(cart, [], profile)
    rows = await session.execute(
        select(CartItem.quantity, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(CartItem.cart_id == cart.id)
        .order_by(Dish.id)
        .execution_options(**fresh)
    )
    lines = [
        (Candidate(dish, restaurant, profile), quantity) for quantity, dish, restaurant in rows
    ]
    return LoadedCart(cart, lines, profile)


async def set_contents(
    session: AsyncSession, cart: Cart, restaurant_id: str | None, quantities: dict[str, int]
) -> None:
    """Replace what is in the cart. The caller holds the lock and commits."""
    if any(quantity > MAX_QUANTITY for quantity in quantities.values()):
        raise AppError(
            "INVALID_INPUT",
            f"A cart can hold at most {MAX_QUANTITY} of one dish. Nothing was changed.",
            "Tell the user about this limit.",
        )
    cart.restaurant_id = restaurant_id if quantities else None
    cart.version += 1
    session.add(cart)
    await session.flush()
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    if quantities:
        await session.execute(
            insert(CartItem),
            [
                {"cart_id": cart.id, "dish_id": dish_id, "quantity": quantity}
                for dish_id, quantity in quantities.items()
            ],
        )


async def view_cart(session: AsyncSession, profile: Profile) -> CartOut:
    return (await load_cart(session, profile)).describe()


async def search_and_remember(
    session: AsyncSession, profile: Profile, filters: SearchFilters
) -> SearchResult:
    """Search on behalf of an AI, and keep the allergens it searched without.

    Otherwise an AI could search with "no peanuts" and later add a peanut dish without
    mentioning the allergen again.
    """
    await _remember_allergens(session, profile, filters.exclude_allergens)
    return await search_restaurants(session, profile, filters)


async def add_to_cart(session: AsyncSession, profile: Profile, data: AddToCart) -> CartOut:
    await _remember_allergens(session, profile, data.exclude_allergens)
    await lock_profile(session, profile)
    current = await load_cart(session, profile)
    dish, restaurant = await _orderable_dish(session, current, data.dish_id)

    if data.replace_cart:
        quantities = {}
    else:
        quantities = current.quantities
        if quantities:
            _require_same_restaurant(current.cart, restaurant)
    quantities[dish.id] = quantities.get(dish.id, 0) + data.quantity
    await set_contents(session, current.cart, restaurant.id, quantities)
    await session.commit()
    return await view_cart(session, profile)


async def update_cart_item(
    session: AsyncSession, profile: Profile, dish_id: str, data: UpdateCartItem
) -> CartOut:
    """Set a quantity, or swap a dish. A swap is one change: a refused one leaves the old dish."""
    await lock_profile(session, profile)
    current = await load_cart(session, profile)
    quantities = current.quantities
    old_quantity = quantities.pop(dish_id.upper(), None)
    if old_quantity is None:
        raise AppError("NOT_FOUND", "This dish is not in the cart.", "Look at the cart first.")

    quantity = old_quantity if data.quantity is None else data.quantity
    if quantity:  # Removing a dish needs no check, so a forbidden one can always go.
        dish, restaurant = await _orderable_dish(
            session, current, data.replace_with_dish_id or dish_id
        )
        _require_same_restaurant(current.cart, restaurant)
        quantities[dish.id] = quantities.get(dish.id, 0) + quantity
    await set_contents(session, current.cart, current.cart.restaurant_id, quantities)
    await session.commit()
    return await view_cart(session, profile)


async def clear_chat_allergen(session: AsyncSession, profile: Profile, allergen: str) -> CartOut:
    """Forget one allergen the user stated in chat.

    Only for the user's own click. No MCP tool may offer this, or a tricked AI could remove an
    allergy. Profile allergens live in another table, so this cannot touch them.
    """
    await lock_profile(session, profile)
    cart = (await load_cart(session, profile)).cart
    if allergen not in cart.extra_allergens:
        raise AppError(
            "NOT_FOUND",
            "This allergen is not on the list from chat.",
            "An allergen in the profile can be changed only in the profile.",
        )
    cart.extra_allergens = [name for name in cart.extra_allergens if name != allergen]
    cart.version += 1  # Any pending confirmation stops working.
    await session.commit()
    return await view_cart(session, profile)


async def _remember_allergens(
    session: AsyncSession, profile: Profile, stated: list[str]
) -> None:
    """Save allergens the user stated in chat, even if the call is refused afterwards.

    So a caller that leaves them out of its next call still cannot add an unsafe dish.
    """
    allergens = tracked_allergens(stated)
    if allergens:
        await lock_profile(session, profile)
        cart = (await load_cart(session, profile)).cart
        if not set(allergens) <= set(cart.extra_allergens):
            cart.extra_allergens = sorted({*cart.extra_allergens, *allergens})
            cart.version += 1
            session.add(cart)
        await session.commit()
    # Refuse a list with an allergen we do not track, but only once the others are safe.
    normalise_allergens(stated)


async def _orderable_dish(
    session: AsyncSession, current: LoadedCart, dish_id: str
) -> tuple[Dish, Restaurant]:
    dish = await find(session, Dish, dish_id)
    restaurant = await find(session, Restaurant, dish.restaurant_id)
    current.require_orderable([(dish, restaurant)])
    return dish, restaurant


def _require_same_restaurant(cart: Cart, restaurant: Restaurant) -> None:
    if restaurant.id != cart.restaurant_id:
        raise AppError(
            "DIFFERENT_RESTAURANT",
            "The cart already has dishes from another restaurant. Nothing was changed.",
            "Ask the user. To start a new cart, add the dish with replace_cart set to true.",
        )
