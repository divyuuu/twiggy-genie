"""Send the ordering steps through the real MCP client. Never import app code here."""

import asyncio
import json
import re
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

# The tool that does the same as each REST route.
ROUTES = [
    ("GET", r"/api/restaurants", "search_restaurants"),
    ("GET", r"/api/restaurants/(?P<restaurant_id>.*)/menu", "get_menu"),
    ("GET", r"/api/cart", "view_cart"),
    ("POST", r"/api/cart/items", "add_to_cart"),
    ("PATCH", r"/api/cart/items/(?P<dish_id>.*)", "update_cart_item"),
    ("POST", r"/api/orders/preview", "preview_order"),
    ("POST", r"/api/orders", "place_order"),
    ("GET", r"/api/orders/(?P<order_id>.*)", "track_order"),
    ("POST", r"/api/orders/(?P<order_id>.*)/cancel", "cancel_order"),
]


class Reply:
    """A tool result that reads like an HTTP response, so the REST helpers accept it.

    Creating one also checks the format that every result and every error must have.
    """

    def __init__(self, result):
        [block] = result.content
        self.text = block.text
        self.everything = result.model_dump_json()
        self.is_error = result.is_error
        self.is_success = not result.is_error
        self._body = json.loads(block.text)
        if result.is_error:
            # Some clients check structured content against the tool's output schema even for an
            # error, and would then hide our message. So an error is only in the text.
            assert result.structured_content is None
            assert set(self._body) == {"error"}
            assert {"code", "message", "hint"} <= set(self._body["error"])
            assert set(self._body["error"]) <= {"code", "message", "hint", "details"}
        else:
            assert result.structured_content == self._body
        # MCP has no status codes. These stand in for them.
        missing = result.is_error and self._body["error"]["code"] == "NOT_FOUND"
        self.status_code = 404 if missing else 422 if result.is_error else 200

    def json(self):
        return self._body


@asynccontextmanager
async def connect(base_url, headers, mode="auto"):
    async with httpx2.AsyncClient(headers=headers, timeout=30) as http:
        transport = streamable_http_client(f"{base_url}/mcp", http_client=http)
        async with Client(transport, mode=mode) as client:
            yield client


def call(base_url, headers, tool, **arguments):
    """Call one tool over a new connection."""

    async def run():
        async with connect(base_url, headers) as client:
            return Reply(await client.call_tool(tool, arguments))

    return asyncio.run(run())


def list_tools(base_url, headers):
    async def run():
        async with connect(base_url, headers) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}

    return asyncio.run(run())


class McpApi:
    """Stands in for the HTTP client the tests use, and sends each step to its MCP tool.

    What has no tool, such as saving a profile, still goes to REST.
    """

    def __init__(self, rest):
        self.rest = rest
        self.base_url = str(rest.base_url).rstrip("/")

    def request(self, method, path, json=None, params=None, headers=None):
        for route_method, pattern, tool in ROUTES:
            match = re.fullmatch(pattern, path)
            if match and method == route_method:
                arguments = match.groupdict() | (json or {}) | (params or {})
                return call(self.base_url, headers, tool, **arguments)
        return self.rest.request(method, path, json=json, params=params, headers=headers)

    def get(self, path, **options):
        return self.request("GET", path, **options)

    def post(self, path, **options):
        return self.request("POST", path, **options)

    def patch(self, path, **options):
        return self.request("PATCH", path, **options)

    def put(self, path, **options):
        return self.request("PUT", path, **options)

    def delete(self, path, **options):
        return self.request("DELETE", path, **options)
