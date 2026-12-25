"""Preview, place, track and cancel.

preview_order stores what the user saw. place_order checks everything again and places the
order only if nothing has changed since.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.guardrails.limits import approvals_for, require_within_max_total
from app.models import Confirmation, Order, OrderItem, Profile, Restaurant
from app.services.carts import LoadedCart, load_cart, set_contents
from app.services.profiles import lock_profile
from app.services.schemas import (
    AddressOut,
    OrderItemOut,
    OrderOut,
    PlaceOrder,
    PreviewOrder,
    PreviewOut,
    RestaurantRef,
)

# Each status and the seconds after placed_at when it starts.
STAGES = {
    "PLACED": 0,
    "ACCEPTED": settings.accepted_after_seconds,
    "PREPARING": settings.preparing_after_seconds,
    "OUT_FOR_DELIVERY": settings.out_for_delivery_after_seconds,
    "DELIVERED": settings.delivered_after_seconds,
}


async def preview_order(
    session: AsyncSession, profile: Profile, data: PreviewOrder
) -> PreviewOut:
    await lock_profile(session, profile)
    await _expire_earlier_previews(session, profile)
    await _remember_limit(session, profile, data.max_total)
    await session.commit()  # Both are kept even if this preview is refused below.

    await lock_profile(session, profile)
    current = await load_cart(session, profile)
    _check_hard_rules(current, current.cart.max_total)
    confirmation = Confirmation(
        user_id=profile.user_id,
        cart_version=current.cart.version,
        cart_hash=_fingerprint(current),
        items=_items(current),
        total=current.total,
        address=_address(profile),
        max_total=current.cart.max_total,
        approvals_required=approvals_for(current.total, profile.budget),
        expires_at=datetime.now(UTC) + timedelta(minutes=settings.confirmation_minutes),
    )
    session.add(confirmation)
    await session.commit()
    return PreviewOut(
        **current.describe().model_dump(),
        confirmation_id=str(confirmation.id),
        expires_at=confirmation.expires_at,
        address=AddressOut(**confirmation.address),
        approvals_required=confirmation.approvals_required,
    )


async def place_order(session: AsyncSession, profile: Profile, data: PlaceOrder) -> OrderOut:
    """Turn a confirmation into one order. Everything here is one transaction."""
    # A second call for this user waits here until the first one has finished.
    await lock_profile(session, profile)
    confirmation = await _own(session, Confirmation, data.confirmation_id, profile)
    now = datetime.now(UTC)
    if confirmation.order_id is not None:
        raise AppError(
            "CONFIRMATION_USED",
            f"This confirmation already created order {confirmation.order_id}.",
            "Do not order again. Track the existing order.",
            order_id=str(confirmation.order_id),
        )
    if confirmation.expires_at <= now:
        raise AppError(
            "CONFIRMATION_EXPIRED",
            "This confirmation is too old, or a newer preview replaced it.",
            "Preview the order again and show it to the user.",
        )

    current = await load_cart(session, profile)
    if current.cart.version != confirmation.cart_version:
        raise AppError(
            "CART_CHANGED",
            "The cart changed after this preview.",
            "Preview the order again and show it to the user.",
        )
    _check_hard_rules(current, confirmation.max_total)
    if _fingerprint(current) != confirmation.cart_hash:
        raise AppError(
            "CONFIRMATION_INVALID",
            "A price, the address or the profile changed after this preview.",
            "Preview the order again and show it to the user.",
        )
    await _require_approvals(session, confirmation, current, data)

    order = Order(
        user_id=profile.user_id,
        restaurant_id=current.cart.restaurant_id,
        total=current.total,
        eta=current.eta.eta_minutes,
        address=confirmation.address,
        placed_at=now,
    )
    session.add(order)
    await session.flush()  # Assigns order.id.
    session.add_all(OrderItem(order_id=order.id, **item) for item in confirmation.items)
    confirmation.used_at = now
    confirmation.order_id = order.id
    current.cart.max_total = None  # The limit was for this order.
    await set_contents(session, current.cart, None, {})  # Empty, ready for the next order.
    await session.commit()
    return await _describe(session, order)


async def track_order(session: AsyncSession, profile: Profile, order_id: str) -> OrderOut:
    return await _describe(session, await _own(session, Order, order_id, profile))


async def cancel_order(session: AsyncSession, profile: Profile, order_id: str) -> OrderOut:
    await lock_profile(session, profile)
    order = await _own(session, Order, order_id, profile)
    now = datetime.now(UTC)
    status = _status(order, now)
    if not _can_cancel(status):
        raise AppError(
            "CANNOT_CANCEL",
            f"This order is {status}. Orders can be cancelled only before PREPARING.",
            "Tell the user the current status.",
        )
    order.cancelled_at = now
    await session.commit()
    return await _describe(session, order)


async def _own[T: (Confirmation, Order)](
    session: AsyncSession, model: type[T], raw_id: str, profile: Profile
) -> T:
    """Find this user's row. Another user's id looks the same as one that does not exist."""
    try:
        row_id = uuid.UUID(raw_id)
    except ValueError:
        row_id = None
    row = row_id and await session.scalar(
        select(model).where(model.id == row_id, model.user_id == profile.user_id)
    )
    if row is None:
        raise AppError(
            "NOT_FOUND",
            f"This user has no {model.__name__.lower()} with this id.",
            "Use the exact id from an earlier result. Never make one up.",
        )
    return row


async def _expire_earlier_previews(session: AsyncSession, profile: Profile) -> None:
    """Only the newest preview counts.

    Otherwise an id from before the user said "under 300" could still place a bigger order.
    """
    now = datetime.now(UTC)
    await session.execute(
        update(Confirmation)
        .where(
            Confirmation.user_id == profile.user_id,
            Confirmation.used_at.is_(None),
            Confirmation.expires_at > now,
        )
        .values(expires_at=now)
    )


async def _remember_limit(session: AsyncSession, profile: Profile, stated: int | None) -> None:
    """Keep the limit the user stated, so that a later preview cannot lose it.

    Leaving it out keeps the old one. Only an order or a new limit ends it.
    """
    if stated is not None:
        cart = (await load_cart(session, profile)).cart
        cart.max_total = stated
        session.add(cart)


def _check_hard_rules(current: LoadedCart, max_total: int | None) -> None:
    """Run by preview_order, and again by place_order. No approval can skip these."""
    if not current.lines:
        raise AppError("EMPTY_CART", "The cart is empty.", "Add a dish first.")
    current.require_orderable(current.dishes)
    require_within_max_total(current.total, max_total)


async def _require_approvals(
    session: AsyncSession, confirmation: Confirmation, current: LoadedCart, data: PlaceOrder
) -> None:
    """Ask for a second yes. The first call is always refused, whatever flags it sends."""
    budget = current.profile.budget
    missing = approvals_for(current.total, budget)
    if confirmation.challenged_at is not None:
        approved = {
            "over_budget": data.approve_over_budget,
            "high_value": data.approve_high_value,
        }
        missing = [name for name in missing if not approved[name]]
    if not missing:
        return
    confirmation.challenged_at = confirmation.challenged_at or datetime.now(UTC)
    await session.commit()
    reasons = {
        "over_budget": f"above the user's budget of Rs {budget}",
        "high_value": "a high-value order",
    }
    flags = " and ".join(f"approve_{name}=true" for name in missing)
    raise AppError(
        "APPROVAL_REQUIRED",
        f"Not placed yet. The total of Rs {current.total} is "
        f"{' and '.join(reasons[name] for name in missing)}.",
        f"Ask the user again and wait for a clear yes. Only then repeat the call with {flags}.",
        approvals_required=missing,
        total=current.total,
        budget=budget,
    )


def _items(current: LoadedCart) -> list[dict]:
    return [
        {
            "dish_id": line.dish.id,
            "name": line.dish.name,
            "unit_price": line.dish.price,
            "quantity": quantity,
        }
        for line, quantity in current.lines
    ]


def _address(profile: Profile) -> dict:
    fields = ("address", "area", "city", "pincode", "lat", "lng", "location_source")
    return {field: getattr(profile, field) for field in fields}


def _fingerprint(current: LoadedCart) -> str:
    """Hash everything the user agreed to, so that any difference shows."""
    agreed = {
        "items": _items(current),
        "address": _address(current.profile),
        "diet": current.profile.diet,
        "allergens": sorted(current.allergens),
        "budget": current.profile.budget,
    }
    return hashlib.sha256(json.dumps(agreed, sort_keys=True).encode()).hexdigest()


def _status(order: Order, now: datetime) -> str:
    """Worked out from the clock, so a restart cannot lose it."""
    if order.cancelled_at is not None:
        return "CANCELLED"
    seconds = (now - order.placed_at).total_seconds()
    reached = [status for status, start in STAGES.items() if seconds >= start]
    return reached[-1] if reached else "PLACED"


def _can_cancel(status: str) -> bool:
    return status in ("PLACED", "ACCEPTED")


async def _describe(session: AsyncSession, order: Order) -> OrderOut:
    restaurant = await session.get_one(Restaurant, order.restaurant_id)
    items = await session.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
    )
    status = _status(order, datetime.now(UTC))
    return OrderOut(
        order_id=str(order.id),
        status=status,
        can_cancel=_can_cancel(status),
        restaurant=RestaurantRef(id=restaurant.id, name=restaurant.name),
        items=[
            OrderItemOut(
                dish_id=item.dish_id,
                name=item.name,
                unit_price=item.unit_price,
                quantity=item.quantity,
                line_total=item.unit_price * item.quantity,
            )
            for item in items
        ],
        total=order.total,
        eta_minutes=order.eta,
        address=AddressOut(**order.address),
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
    )
