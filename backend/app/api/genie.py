"""Genie over HTTP. The browser sends only its message, or the id of the card it confirms."""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.agent import limits, store, texts
from app.agent.store import Opening, Question
from app.agent.stream import EventResponse
from app.agent.turn import Turn
from app.api.deps import Bearer, CurrentProfile, Session
from app.core.config import settings

router = APIRouter(prefix="/api/genie", tags=["genie"])

# asyncio keeps only weak references, so a running turn could disappear without this.
_running: set[asyncio.Task] = set()


class MessageIn(BaseModel):
    # A history, a preview or an approval from the browser is an error, not something to ignore.
    model_config = ConfigDict(extra="forbid")

    message: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]+$"
        ),
    ]


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str
    # Empty for the first yes. The button of an approval card names what it approves.
    approve: list[Literal["over_budget", "high_value"]] = []


class ChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice_id: str
    dish_id: str


@router.post("/messages")
async def send_message(
    body: MessageIn, request: Request, bearer: Bearer, profile: CurrentProfile, session: Session
) -> EventResponse:
    """Send a message and stream the answer."""
    await limits.count_message(session, profile.user_id, _address(request))
    opening = await store.begin(session, profile.user_id)
    return await _start(session, bearer.credentials, profile.user_id, body.message, opening)


@router.post("/confirm")
async def confirm(
    body: ConfirmIn, bearer: Bearer, profile: CurrentProfile, session: Session
) -> EventResponse:
    """The Confirm button. It never needs the model, so no usage limit applies."""
    kind = "approval" if body.approve else "order"
    pressed = Question(kind, body.confirmation_id, tuple(body.approve))
    opening = await store.begin(session, profile.user_id, pressed)
    return await _start(
        session, bearer.credentials, profile.user_id, "Confirm", opening, pressed=True
    )


@router.post("/choose")
async def choose(
    body: ChoiceIn, bearer: Bearer, profile: CurrentProfile, session: Session
) -> EventResponse:
    """A tap on one of the options. It never needs the model, so no usage limit applies."""
    tapped = (body.choice_id, body.dish_id)
    opening = await store.begin(session, profile.user_id, tapped=tapped)
    text = texts.PICKED[opening.question.position(*tapped)]
    return await _start(session, bearer.credentials, profile.user_id, text, opening)


@router.get("/chat")
async def read_chat(profile: CurrentProfile, session: Session) -> dict:
    """This user's own conversation, for example after a reload."""
    return await store.read_chat(session, profile.user_id)


async def _start(
    session: Session, token: str, user_id: UUID, text: str, opening: Opening, pressed: bool = False
) -> EventResponse:
    await session.commit()
    # Give the connection back now. The answer takes seconds, and there are only a few of them.
    await session.close()
    turn = Turn(token, user_id, text, opening, pressed)
    task = asyncio.create_task(turn.run())
    _running.add(task)
    task.add_done_callback(_running.discard)
    return EventResponse(turn.events)


def _address(request: Request) -> str:
    """The visitor's address. On Render, Cloudflare sets this header and refuses a fake one."""
    direct = request.client.host if request.client else "unknown"
    if settings.render_external_hostname:
        return request.headers.get("CF-Connecting-IP", direct)
    return direct
