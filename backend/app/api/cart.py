from fastapi import APIRouter

from app.api.deps import CurrentProfile, Session
from app.services import carts
from app.services.schemas import AddToCart, CartOut, UpdateCartItem

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("")
async def view_cart(profile: CurrentProfile, session: Session) -> CartOut:
    return await carts.view_cart(session, profile)


@router.post("/items")
async def add_to_cart(body: AddToCart, profile: CurrentProfile, session: Session) -> CartOut:
    return await carts.add_to_cart(session, profile, body)


@router.patch("/items/{dish_id}")
async def update_cart_item(
    dish_id: str, body: UpdateCartItem, profile: CurrentProfile, session: Session
) -> CartOut:
    return await carts.update_cart_item(session, profile, dish_id, body)


@router.delete("/allergens/{allergen}")
async def clear_chat_allergen(
    allergen: str, profile: CurrentProfile, session: Session
) -> CartOut:
    """For the user's own click in the app. Deliberately not an MCP tool."""
    return await carts.clear_chat_allergen(session, profile, allergen)
