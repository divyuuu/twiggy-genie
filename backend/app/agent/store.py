"""Genie's memory in the database. Every function works on one user's rows only."""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import options
from app.agent.approval import stated_limit
from app.core.config import settings
from app.core.db import new_session
from app.core.errors import AppError
from app.models import GenieChat, GenieMessage

MAX_MESSAGES = 20
# About 30,000 tokens. It keeps a long chat affordable.
MAX_HISTORY_CHARS = 120_000
# A turn stops itself long before this, so two turns can never overlap.
BUSY_MARGIN_SECONDS = 60


@dataclass(frozen=True)
class Question:
    """What Genie asked last: "order", "approval", "replace_cart" or "choice"."""

    kind: str
    confirmation_id: str | None = None
    approvals: tuple[str, ...] = ()
    # The options on the cards. See options.build.
    choice: dict | None = None

    @property
    def open_id(self) -> str | None:
        """The id that a yes or a tap must name."""
        return self.choice["choice_id"] if self.choice else self.confirmation_id

    def position(self, choice_id: str, dish_id: str) -> int | None:
        """Where this dish is among the open options, or None if it is not one of them."""
        if self.choice is None or self.open_id != choice_id:
            return None
        dishes = [option["dish_id"] for option in self.choice["options"]]
        return dishes.index(dish_id) if dish_id in dishes else None

    def for_the_browser(self) -> dict | None:
        """What the Confirm button, or a tap on an option, has to send back."""
        if self.choice is not None:
            return {"kind": self.kind, "choice_id": self.open_id}
        if self.confirmation_id is None:
            return None
        return {
            "kind": self.kind,
            "confirmation_id": self.confirmation_id,
            "approvals": list(self.approvals),
        }


@dataclass(frozen=True)
class Opening:
    """What is known when a turn starts."""

    question: Question | None
    last_order_id: str | None
    history: list[dict]
    # The price limit that the user wrote in an earlier message, for the order they are planning.
    limit: int | None


async def begin(
    session: AsyncSession,
    user_id: uuid.UUID,
    pressed: Question | None = None,
    tapped: tuple[str, str] | None = None,
) -> Opening:
    """Start a turn, and take the open question out of the database.

    Taking it out means that one yes can never count twice. pressed is what the Confirm button
    sent. It must be exactly the question that is open. tapped is a choice_id and a dish_id, and
    must be one of the open options. The caller commits.
    """
    new_row = insert(GenieChat).values(user_id=user_id, approvals=[])
    await session.execute(new_row.on_conflict_do_nothing())
    chat = await session.get_one(GenieChat, user_id, with_for_update=True)
    now = datetime.now(UTC)
    if chat.busy_until is not None and chat.busy_until > now:
        raise AppError(
            "BUSY",
            "Genie is still answering your last message.",
            "Wait until that answer is complete.",
        )
    question = await _question(session, chat)
    if pressed is not None and pressed != question:
        raise AppError(
            "CONFIRMATION_INVALID",
            "This preview is not waiting for a yes any more.",
            "If it was already confirmed, the order is in the chat. If not, ask for a new preview.",
        )
    if tapped is not None and (question is None or question.position(*tapped) is None):
        raise options.closed()
    chat.question = chat.confirmation_id = None
    chat.approvals = []
    chat.busy_until = now + timedelta(seconds=settings.genie_turn_seconds + BUSY_MARGIN_SECONDS)
    recent = list(await session.scalars(_newest(user_id)))
    return Opening(question, chat.last_order_id, _history(recent), _limit(recent))


async def finish(
    user_id: uuid.UUID, message: GenieMessage, question: Question | None, last_order_id: str | None
) -> None:
    """Save the turn, and let the next one start."""
    async with new_session() as session:
        chat = await session.get_one(GenieChat, user_id, with_for_update=True)
        chat.question = question.kind if question and not question.choice else None
        chat.confirmation_id = question.open_id if question else None
        chat.approvals = list(question.approvals) if question else []
        chat.last_order_id = last_order_id
        chat.busy_until = None
        session.add(message)
        await session.flush()
        newest = _newest(user_id).with_only_columns(GenieMessage.id)
        await session.execute(
            delete(GenieMessage).where(
                GenieMessage.user_id == user_id, GenieMessage.id.not_in(newest)
            )
        )
        await session.commit()


async def read_chat(session: AsyncSession, user_id: uuid.UUID) -> dict:
    """The conversation as the browser shows it after a reload."""
    chat = await session.get(GenieChat, user_id)
    messages = list(await session.scalars(_newest(user_id)))[::-1]
    question = await _question(session, chat) if chat else None
    return {
        "messages": [{"text": m.text, "reply": m.reply, "card": m.card} for m in messages],
        "waiting_for": question.for_the_browser() if question else None,
        "busy": bool(chat and chat.busy_until and chat.busy_until > datetime.now(UTC)),
    }


def storable(value: object) -> object:
    """Postgres cannot store the NUL character, and a model could write one."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [storable(item) for item in value]
    if isinstance(value, dict):
        return {storable(key): storable(item) for key, item in value.items()}
    return value


async def _question(session: AsyncSession, chat: GenieChat) -> Question | None:
    if chat.question is not None:
        return Question(chat.question, chat.confirmation_id, tuple(chat.approvals))
    if chat.confirmation_id is None:
        return None
    # Options are open. finish() saved them with the latest message.
    latest = _newest(chat.user_id).with_only_columns(GenieMessage.card).limit(1)
    question = Question("choice", choice=(await session.scalar(latest))["data"])
    return question if question.open_id == chat.confirmation_id else None


def _newest(user_id: uuid.UUID) -> Select[tuple[GenieMessage]]:
    return (
        select(GenieMessage)
        .where(GenieMessage.user_id == user_id)
        .order_by(GenieMessage.id.desc())
        .limit(MAX_MESSAGES)
    )


def _limit(newest_first: list[GenieMessage]) -> int | None:
    """An order ends the limit, as it does on the server."""
    for message in newest_first:
        card = message.card
        if card and card["type"] == "order" and card["data"]["status"] == "PLACED":
            return None
        if (limit := stated_limit(message.text)) is not None:
            return limit
    return None


def _history(newest_first: list[GenieMessage]) -> list[dict]:
    """The latest messages for the model, oldest first. Only whole turns are left out."""
    kept, size = [], 0
    for message in newest_first:
        size += len(json.dumps(message.transcript, ensure_ascii=False))
        if size > MAX_HISTORY_CHARS:
            break
        kept.append(message.transcript)
    return [entry for transcript in reversed(kept) for entry in transcript]
