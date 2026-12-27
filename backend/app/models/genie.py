import uuid
from datetime import datetime

from sqlalchemy import ARRAY, BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GenieChat(Base):
    """One row per user: the question Genie is waiting on, and whether it is answering now."""

    __tablename__ = "genie_chats"
    __table_args__ = (
        CheckConstraint(
            "question IN ('order', 'approval', 'replace_cart', 'choice')", name="question"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Set only when the question was the last thing the user saw. The next message clears it.
    question: Mapped[str | None] = mapped_column(Text)
    # The preview that "order" and "approval" are about.
    confirmation_id: Mapped[str | None] = mapped_column(Text)
    # What "approval" asks for: over_budget, high_value or both.
    approvals: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    # The options that "choice" is about, as the user saw them, with the quantity and the limit.
    choice: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    last_order_id: Mapped[str | None] = mapped_column(Text)
    # A time and not a flag, so that a crash cannot lock the user out.
    busy_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GenieMessage(Base):
    """One message from the user, and everything Genie did and said about it."""

    __tablename__ = "genie_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    reply: Mapped[str] = mapped_column(Text)
    # The preview, approval or order shown with the reply: {"type": ..., "data": ...}
    card: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    # The same messages as the model saw them, with tool calls and results.
    transcript: Mapped[list[dict]] = mapped_column(JSONB)


class GenieUsage(Base):
    """Counters for the rate limits and the daily spend. One row per counter and time window."""

    __tablename__ = "genie_usage"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    used: Mapped[int] = mapped_column(BigInteger)
