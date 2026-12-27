"""Sends a turn to the browser as server-sent events, and notices if the browser is gone."""

import asyncio
import json
from collections.abc import AsyncIterator

from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

PING_SECONDS = 15  # Proxies close a connection that is silent for too long.
DELIVERY_SECONDS = 10


class EventStream:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[str | asyncio.Event | None] = asyncio.Queue()
        self._closed = asyncio.Event()

    def send(self, event: str, data: object) -> None:
        # json.dumps escapes line breaks, so data can never start an event of its own.
        self._queue.put_nowait(f"event: {event}\ndata: {json.dumps(data)}\n\n")

    def end(self) -> None:
        self._queue.put_nowait(None)

    async def all_delivered(self) -> bool:
        """Wait until the browser took everything sent so far. False if it is gone."""
        marker = asyncio.Event()
        self._queue.put_nowait(marker)
        waits = [asyncio.create_task(event.wait()) for event in (marker, self._closed)]
        await asyncio.wait(waits, timeout=DELIVERY_SECONDS, return_when=asyncio.FIRST_COMPLETED)
        for wait in waits:
            wait.cancel()
        return marker.is_set() and not self._closed.is_set()

    async def body(self) -> AsyncIterator[str]:
        while True:
            try:
                async with asyncio.timeout(PING_SECONDS):
                    item = await self._queue.get()
            except TimeoutError:
                yield ": ping\n\n"
                continue
            if item is None:
                return
            if isinstance(item, asyncio.Event):
                item.set()  # Every earlier yield has returned, so all of it was sent.
            else:
                yield item

    def close(self) -> None:
        self._closed.set()


class EventResponse(StreamingResponse):
    def __init__(self, events: EventStream) -> None:
        headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        super().__init__(events.body(), media_type="text/event-stream", headers=headers)
        self._events = events

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._events.close()  # Finished, or the browser disconnected.
