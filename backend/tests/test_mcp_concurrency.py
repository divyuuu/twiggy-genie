"""Real parallel tool calls, held inside a real Postgres. The MCP twin of test_concurrency.py."""

import asyncio
from collections import Counter
from contextlib import AsyncExitStack

import asyncpg
import pytest

from tests.conftest import DATABASE_URL
from tests.mcp_api import McpApi, Reply, connect
from tests.ordering import (
    add,
    cart,
    fill_cart,
    ok,
    open_menus,
    place,
    preview,
    previewed,
    quantities,
    refused,
)
from tests.test_concurrency import WAITING, one_order_and_the_rest_refused


@pytest.fixture
def api(api):
    return McpApi(api)


def call_together(base_url, calls, hold_writes_to=None):
    """Make every (headers, tool, arguments) call at the same time, each from its own client.

    With hold_writes_to, no call can write to that table until all of them are waiting inside
    Postgres. See send_together in test_concurrency.py.
    """

    async def run():
        async with AsyncExitStack() as stack:
            clients = []
            for headers, _, _ in calls:
                clients.append(await stack.enter_async_context(connect(base_url, headers)))
                await clients[-1].list_tools()  # So that only the call itself is left to do.

            def start():
                return [
                    asyncio.create_task(client.call_tool(tool, arguments))
                    for client, (_, tool, arguments) in zip(clients, calls, strict=True)
                ]

            if hold_writes_to is None:
                return [Reply(result) for result in await asyncio.gather(*start())]

            blocker = await asyncpg.connect(DATABASE_URL)
            watcher = await asyncpg.connect(DATABASE_URL)
            try:
                async with asyncio.timeout(20):
                    async with blocker.transaction():
                        # Allows reads, blocks inserts, updates and deletes.
                        await blocker.execute(f"lock table {hold_writes_to} in share mode")
                        tasks = start()
                        while await watcher.fetchval(WAITING) < len(calls):
                            await asyncio.sleep(0.01)
                return [Reply(result) for result in await asyncio.gather(*tasks)]
            finally:
                await blocker.close()
                await watcher.close()

    return asyncio.run(run())


def test_two_place_order_calls_inside_postgres_together_create_one_order(api, login, base_url):
    headers = login()
    arguments = {"confirmation_id": previewed(api, headers)}
    replies = call_together(base_url, [(headers, "place_order", arguments)] * 2, "orders")
    one_order_and_the_rest_refused(headers, replies)


def test_twenty_place_order_calls_at_once_create_one_order(api, login, base_url):
    headers = login()
    arguments = {"confirmation_id": previewed(api, headers)}
    replies = call_together(base_url, [(headers, "place_order", arguments)] * 20)
    one_order_and_the_rest_refused(headers, replies)


def test_two_approved_calls_together_create_one_order(api, login, base_url):
    headers = login()
    fill_cart(api, headers, 2001)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, confirmation_id), "APPROVAL_REQUIRED")
    arguments = {"confirmation_id": confirmation_id, "approve_high_value": True}
    replies = call_together(base_url, [(headers, "place_order", arguments)] * 2, "orders")
    one_order_and_the_rest_refused(headers, replies)


def test_two_adds_together_both_count(api, login, base_url):
    headers = login()
    arguments = {"dish_id": "D0001", "quantity": 2}
    replies = call_together(base_url, [(headers, "add_to_cart", arguments)] * 2, "cart_items")
    assert all(reply.is_success for reply in replies)
    assert quantities(cart(api, headers)) == {"D0001": 4}


def test_two_adds_together_cannot_mix_restaurants(api, login, base_url):
    headers = login()
    calls = [(headers, "add_to_cart", {"dish_id": menu[0]["id"]}) for menu in open_menus()[:2]]
    replies = call_together(base_url, calls, "cart_items")
    assert Counter(reply.is_success for reply in replies) == {True: 1, False: 1}
    refused(next(reply for reply in replies if reply.is_error), "DIFFERENT_RESTAURANT")
    assert len(cart(api, headers)["items"]) == 1


def test_calls_from_many_users_at_once_never_mix_them_up(api, login, base_url):
    dishes = [dish["id"] for dish in open_menus()[0][:10]]
    users = [login() for _ in dishes]
    for headers, dish_id in zip(users, dishes, strict=True):
        ok(add(api, headers, dish_id))
    calls = [(headers, "view_cart", {}) for _ in range(3) for headers in users]
    replies = call_together(base_url, calls)
    assert [quantities(ok(reply)) for reply in replies] == [{d: 1} for d in dishes] * 3
