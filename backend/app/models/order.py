import uuid
from datetime import datetime

from sqlalchemy import ARRAY, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Confirmation(Base):
    """What one preview showed the user. It can become one order, once."""

    __tablename__ = "confirmations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    cart_version: Mapped[int]
    # A hash of everything the user agreed to: dishes, prices, address and profile.
    cart_hash: Mapped[str] = mapped_column(Text)
    items: Mapped[list[dict]] = mapped_column(JSONB)
    total: Mapped[int]
    address: Mapped[dict] = mapped_column(JSONB)
    max_total: Mapped[int | None]
    approvals_required: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # When place_order told the caller to ask the user again.
    challenged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id"), unique=True)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    total: Mapped[int]
    eta: Mapped[int]
    address: Mapped[dict] = mapped_column(JSONB)
    # There is no status column: the status is worked out from these two times.
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderItem(Base):
    """Keeps the name and price the user agreed to, even if the menu changes later."""

    __tablename__ = "order_items"

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    unit_price: Mapped[int]
    quantity: Mapped[int]
