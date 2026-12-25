import uuid

from sqlalchemy import ARRAY, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    # Set by the first dish, and empty again when the last one leaves.
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    # Allergens stated in chat. An AI can only add to them. Only the user can clear one.
    extra_allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # The price limit from the latest preview that stated one. An order ends it.
    max_total: Mapped[int | None]
    # Goes up with every change, which makes earlier confirmations useless.
    version: Mapped[int]


class CartItem(Base):
    __tablename__ = "cart_items"

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
