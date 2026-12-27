"""One call to the Claude API: streaming, errors, and what it costs."""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import TYPE_CHECKING

import httpx2

from app.agent import limits
from app.core.config import settings
from app.core.errors import describe_crash

if TYPE_CHECKING:  # See load_sdk.
    from anthropic import AsyncAnthropic
    from anthropic.types import Message, Usage

logger = logging.getLogger(__name__)

# Pinned, because the SDK would otherwise read another address from the environment.
API_URL = "https://api.anthropic.com"
TIMEOUT = httpx2.Timeout(20, connect=5)  # Seconds without any data.
MAX_TOKENS = 4000
EFFORT = "low"
# Tests replace this, so that no test reaches the real API.
transport: httpx2.AsyncBaseTransport | None = None


@dataclass(frozen=True)
class Price:
    """Millionths of a dollar for one token, which is dollars for a million tokens."""

    input: float
    cache_write: float
    cache_read: float
    output: float


PRICES = {"claude-haiku-5-5": Price(input=0.10, cache_write=0.125, cache_read=0.01, output=0.50)}
# Above every current model, so that a model without a price here cannot get past the cap.
UNKNOWN_PRICE = Price(input=10, cache_write=12.5, cache_read=1, output=50)
# Haiku 5.5 costs five times as much when the prompt is longer than this.
LONG_PROMPT_TOKENS, LONG_PROMPT_FACTOR = 100_000, 5


class LlmUnavailable(Exception):
    """The model cannot answer now. The message is for the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


UNAVAILABLE = LlmUnavailable("GENIE_UNAVAILABLE", "I cannot think right now. Please try again.")
CAP_REACHED = LlmUnavailable(
    "SPEND_CAP_REACHED",
    "I have reached my limit for today and will be back after midnight UTC.",
)


async def load_sdk() -> ModuleType:
    """Importing the Anthropic SDK takes seconds, and much longer on a small server.

    So it runs in a thread after the server has started. REST and /mcp do not wait for it.
    """
    return await asyncio.to_thread(importlib.import_module, "anthropic")


async def new_client() -> AsyncAnthropic:
    key = settings.genie_llm_key.get_secret_value()
    if not key:
        # Without this check the SDK would look for other credentials on the machine.
        logger.error("GENIE_LLM_KEY is not set")
        raise UNAVAILABLE
    sdk = await load_sdk()
    options = {"transport": transport} if transport else {}
    return sdk.AsyncAnthropic(
        api_key=key,
        base_url=API_URL,
        timeout=TIMEOUT,
        max_retries=1,
        http_client=sdk.DefaultAsyncHttpxClient(**options),
    )


async def reply(
    client: AsyncAnthropic,
    system: str,
    tools: list[dict],
    messages: list[dict],
    on_text: Callable[[str, bool], None],
) -> Message:
    """Stream one reply. on_text gets each piece, and whether a new paragraph starts with it."""
    request = {
        "model": settings.genie_model,
        "max_tokens": MAX_TOKENS,
        "output_config": {"effort": EFFORT},
        "tools": tools,
        # Two cache points: one that all users share, and one that grows with the conversation.
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "cache_control": {"type": "ephemeral"},
        "messages": messages,
    }
    booked = _highest_cost(request)
    day = await limits.book_spend(booked)
    if day is None:
        raise CAP_REACHED
    cost = booked  # Kept if the call breaks off, because nobody can say what it cost.
    started = new_paragraph = False
    try:
        async with client.messages.stream(**request) as stream:
            async for event in stream:
                started = True
                if event.type == "content_block_start":
                    new_paragraph = True
                elif event.type == "text":
                    on_text(event.text, new_paragraph)
                    new_paragraph = False
            message = await stream.get_final_message()
        if message.stop_reason is None:
            raise ConnectionError("the reply was cut off")
        cost = price_of(message.usage)
        return message
    except Exception as error:
        sdk = await load_sdk()
        refused = isinstance(error, sdk.APIStatusError) and not started
        if refused or isinstance(error.__cause__, httpx2.ConnectError | httpx2.ConnectTimeout):
            cost = 0  # It never began.
        status = getattr(error, "status_code", None)
        logger.error("the model failed: %s, status %s", describe_crash(error), status)
        raise UNAVAILABLE from None
    finally:
        if cost != booked:
            await limits.correct_spend(day, cost - booked)


def _price() -> Price:
    return PRICES.get(settings.genie_model, UNKNOWN_PRICE)


def _highest_cost(request: dict) -> int:
    """Real text has 3 to 4 bytes in a token. Counting only 2 leaves room for any language."""
    prompt_tokens = len(json.dumps(request, ensure_ascii=False).encode()) // 2
    price = _price()
    return _total(prompt_tokens, prompt_tokens * price.cache_write + MAX_TOKENS * price.output)


def price_of(usage: Usage) -> int:
    """What a reply cost, in millionths of a dollar."""
    price = _price()
    written = usage.cache_creation_input_tokens or 0
    read = usage.cache_read_input_tokens or 0
    return _total(
        usage.input_tokens + written + read,
        usage.input_tokens * price.input
        + written * price.cache_write
        + read * price.cache_read
        + usage.output_tokens * price.output,
    )


def _total(prompt_tokens: int, cost: float) -> int:
    return round(cost * (LONG_PROMPT_FACTOR if prompt_tokens > LONG_PROMPT_TOKENS else 1))
