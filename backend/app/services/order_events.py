"""Pushes an order to the browser at every change of its status.

Each open stream looks at the order every two seconds. So a cancel from the chat or another tab
arrives too, and there is no timer or saved state that a restart could lose.
"""

import asyncio
import logging
import signal
import time

from starlette.types import Receive, Scope, Send

from app.agent.stream import EventResponse, EventStream
from app.core.db import new_session
from app.models import Profile
from app.services import orders
from app.services.schemas import OrderOut

CHECK_SECONDS = 2
MAX_SECONDS = 600  # The browser goes on by asking, so a stream never has to stay open for ever.
OVER = ("DELIVERED", "CANCELLED")

logger = logging.getLogger(__name__)


class OrderResponse(EventResponse):
    """An open stream for one order. The checks run exactly as long as this answer."""

    def __init__(self, profile: Profile, order: OrderOut) -> None:
        self._stream = EventStream()
        super().__init__(self._stream)
        self._profile = profile
        self._order = order

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        checks = asyncio.create_task(_push_changes(self._stream, self._profile, self._order))
        try:
            await super().__call__(scope, receive, send)
        finally:
            checks.cancel()  # The order is over, or the browser is gone.


async def _push_changes(stream: EventStream, profile: Profile, order: OrderOut) -> None:
    give_up_at = time.monotonic() + MAX_SECONDS
    try:
        _send(stream, order)
        while order.status not in OVER and time.monotonic() < give_up_at:
            await asyncio.sleep(CHECK_SECONDS)
            if _server_is_stopping():
                return
            # A new session for each check. There are only a few connections, and a stream that
            # kept one while it waits would block every other request.
            async with new_session() as session:
                latest = await orders.track_order(session, profile, order.order_id)
            if latest.status != order.status:
                _send(stream, latest)
            order = latest
    except Exception as error:
        # Log only the type: driver messages can contain connection details.
        logger.error("an order stream ended early: %s", type(error).__name__)
    finally:
        stream.end()


def _send(stream: EventStream, order: OrderOut) -> None:
    stream.send("order", order.model_dump(mode="json"))


def _server_is_stopping() -> bool:
    """True after Render asked the server to stop.

    uvicorn first waits for every open answer, and only then runs our own shutdown code. So ask
    uvicorn itself: the function it registered for SIGTERM belongs to the running server.
    """
    server = getattr(signal.getsignal(signal.SIGTERM), "__self__", None)
    return getattr(server, "should_exit", False)
