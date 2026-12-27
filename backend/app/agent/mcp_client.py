"""Genie's only way to the tools: a real MCP client with the user's own token.

The requests go through the whole /mcp app, with its token check and its input checks. They only
skip the network, because the server is in this same process.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.agent import options
from app.core.errors import AppError, describe_crash
from app.mcp.server import mcp_app

logger = logging.getLogger(__name__)

URL = "http://localhost:8000/mcp"  # Never opened. /mcp only checks the host name.
TOOL_SECONDS = 20
# The model never gets this one. Only turn.py calls it, after the user's yes.
PLACE_ORDER = "place_order"


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    output: dict

    @property
    def code(self) -> str | None:
        return None if self.ok else self.output["error"]["code"]

    @property
    def message(self) -> str:
        return "" if self.ok else self.output["error"]["message"]

    @property
    def details(self) -> dict:
        return {} if self.ok else self.output["error"].get("details", {})


def refusal(error: AppError) -> ToolResult:
    return ToolResult(False, error.as_dict())


@asynccontextmanager
async def connect(token: str) -> AsyncIterator[Client]:
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=mcp_app), headers=headers, timeout=TOOL_SECONDS
        ) as http,
        Client(streamable_http_client(URL, http_client=http)) as client,
    ):
        yield client


async def tools_for_the_model(client: Client) -> list[dict]:
    """The server's own descriptions, so the rules are written in one place."""
    tools = [
        {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
        for tool in (await client.list_tools()).tools
        if tool.name != PLACE_ORDER
    ]
    return [options.for_the_model(t) if t["name"] == options.SEARCH else t for t in tools]


async def call(client: Client, tool: str, arguments: dict) -> ToolResult:
    """Every failure comes back as a result. The caller then never has to guess."""
    try:
        async with asyncio.timeout(TOOL_SECONDS):
            result = await client.call_tool(tool, arguments)
        return ToolResult(not result.is_error, json.loads(result.content[0].text))
    except Exception as error:
        logger.error("no result from tool %r: %s", tool, describe_crash(error))
        return refusal(
            AppError(
                "INTERNAL_ERROR",
                "This tool gave no answer.",
                "Do not tell the user that it worked. Look at the cart or the order first.",
            )
        )
