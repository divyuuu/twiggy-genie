from fastapi import APIRouter

from app.api.deps import CurrentProfile, Session
from app.services import orders
from app.services.schemas import OrderOut, PlaceOrder, PreviewOrder, PreviewOut

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview")
async def preview_order(
    body: PreviewOrder, profile: CurrentProfile, session: Session
) -> PreviewOut:
    return await orders.preview_order(session, profile, body)


@router.post("")
async def place_order(body: PlaceOrder, profile: CurrentProfile, session: Session) -> OrderOut:
    return await orders.place_order(session, profile, body)


@router.get("/{order_id}")
async def track_order(order_id: str, profile: CurrentProfile, session: Session) -> OrderOut:
    return await orders.track_order(session, profile, order_id)


@router.post("/{order_id}/cancel")
async def cancel_order(order_id: str, profile: CurrentProfile, session: Session) -> OrderOut:
    return await orders.cancel_order(session, profile, order_id)
