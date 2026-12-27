"""What this user ordered before, and what they usually order. It only reads.

An old order is no promise: every dish is checked against today's rules. The cart and the preview
check it again and use today's price.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.rules import blocked_reasons
from app.models import Dish, Order, OrderItem, Profile, Restaurant
from app.services.profiles import effective_allergens
from app.services.schemas import RestaurantRef

ORDERS_SHOWN = 5


class PastRestaurant(RestaurantRef):
    is_open: bool


class PastDish(BaseModel):
    dish_id: str
    name: str
    quantity: int
    orderable: bool
    blocked_reasons: list[str]


class Usual(BaseModel):
    restaurant: PastRestaurant
    dishes: list[PastDish]


class PastOrder(Usual):
    order_id: str
    placed_at: datetime
    # What the user agreed to then. Today's prices can be different.
    total: int


class PastOrders(BaseModel):
    orders: list[PastOrder]
    usual: Usual | None


@dataclass
class Placed:
    """One order from the database, with its dishes."""

    order: Order
    restaurant: Restaurant
    lines: list[tuple[OrderItem, Dish]]

    @property
    def dish_ids(self) -> set[str]:
        return {dish.id for _, dish in self.lines}


async def past_orders(session: AsyncSession, profile: Profile) -> PastOrders:
    allergens = await effective_allergens(session, profile)
    placed = await _placed(session, profile)

    def describe(restaurant: Restaurant, lines: list[tuple[OrderItem, Dish]]) -> dict:
        dishes = []
        for item, dish in lines:
            reasons = blocked_reasons(dish, restaurant, profile.diet, allergens, profile.city)
            dishes.append(
                PastDish(
                    dish_id=dish.id,
                    name=item.name,
                    quantity=item.quantity,
                    orderable=not reasons,
                    blocked_reasons=reasons,
                )
            )
        return {
            "restaurant": PastRestaurant(
                id=restaurant.id, name=restaurant.name, is_open=restaurant.is_open
            ),
            "dishes": dishes,
        }

    return PastOrders(
        orders=[
            PastOrder(
                order_id=str(p.order.id),
                placed_at=p.order.placed_at,
                total=p.order.total,
                **describe(p.restaurant, p.lines),
            )
            for p in placed[:ORDERS_SHOWN]
        ],
        usual=Usual(**describe(*_usual(placed))) if placed else None,
    )


async def _placed(session: AsyncSession, profile: Profile) -> list[Placed]:
    """All orders of this user that were not cancelled, newest first."""
    rows = await session.execute(
        select(Order, Restaurant, OrderItem, Dish)
        .join(Restaurant, Order.restaurant_id == Restaurant.id)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(Dish, OrderItem.dish_id == Dish.id)
        .where(Order.user_id == profile.user_id, Order.cancelled_at.is_(None))
        .order_by(Order.placed_at.desc(), Order.id, Dish.id)
    )
    placed: dict = {}
    for order, restaurant, item, dish in rows:
        placed.setdefault(order.id, Placed(order, restaurant, [])).lines.append((item, dish))
    return list(placed.values())


def _usual(placed: list[Placed]) -> tuple[Restaurant, list[tuple[OrderItem, Dish]]]:
    """The restaurant with the most orders, and the dishes that are in most of those orders.

    placed is newest first, and that decides every tie: the first one with the highest count wins.
    """
    visits = Counter(p.restaurant.id for p in placed)
    favourite = next(p for p in placed if visits[p.restaurant.id] == max(visits.values()))
    here = [p for p in placed if p.restaurant.id == favourite.restaurant.id]

    times = Counter(dish_id for p in here for dish_id in p.dish_ids)
    top = {dish_id for dish_id, count in times.items() if count == max(times.values())}
    newest = next(p for p in here if p.dish_ids & top)
    return newest.restaurant, [line for line in newest.lines if line[1].id in top]
