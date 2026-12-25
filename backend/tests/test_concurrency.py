"""Real parallel requests to the running server and a real Postgres. Nothing is mocked."""

import asyncio
from collections import Counter

import asyncpg
import httpx2

from tests.conftest import DATABASE_URL
from tests.ordering import (
    cart,
    fill_cart,
    ok,
    open_menus,
    order_count,
    place,
    preview,
    previewed,
    quantities,
    refused,
)

WAITING = (
    "select count(*) from pg_stat_activity "
    "where datname = current_database() and wait_event_type = 'Lock'"
)


def send_together(base_url, headers, path, bodies, hold_writes_to=None):
    """POST every body at the same time.

    With hold_writes_to, no request can write to that table until all of them are waiting
    inside Postgres. That forces the worst timing: without a lock of our own, every request
    would already have passed its checks.
    """

    async def run():
        async with httpx2.AsyncClient(base_url=base_url, headers=headers, timeout=30) as client:

            def start():
                return [asyncio.create_task(client.post(path, json=body)) for body in bodies]

            if hold_writes_to is None:
                return await asyncio.gather(*start())

            blocker = await asyncpg.connect(DATABASE_URL)
            watcher = await asyncpg.connect(DATABASE_URL)
            try:
                async with asyncio.timeout(20):
                    async with blocker.transaction():
                        # Allows reads, blocks inserts, updates and deletes.
                        await blocker.execute(f"lock table {hold_writes_to} in share mode")
                        requests = start()
                        while await watcher.fetchval(WAITING) < len(bodies):
                            await asyncio.sleep(0.01)
                return await asyncio.gather(*requests)
            finally:
                await blocker.close()
                await watcher.close()

    return asyncio.run(run())


def one_order_and_the_rest_refused(headers, responses):
    placed = [r.json()["order_id"] for r in responses if r.is_success]
    assert len(placed) == 1, [r.text for r in responses]
    for response in responses:
        if response.is_error:
            assert refused(response, "CONFIRMATION_USED")["details"]["order_id"] == placed[0]
    assert order_count(headers) == 1


def test_two_place_order_calls_inside_postgres_together_create_one_order(api, login, base_url):
    headers = login()
    body = {"confirmation_id": previewed(api, headers)}
    responses = send_together(base_url, headers, "/api/orders", [body] * 2, "orders")
    one_order_and_the_rest_refused(headers, responses)


def test_twenty_place_order_calls_at_once_create_one_order(api, login, base_url):
    headers = login()
    body = {"confirmation_id": previewed(api, headers)}
    responses = send_together(base_url, headers, "/api/orders", [body] * 20)
    one_order_and_the_rest_refused(headers, responses)


def test_two_approved_calls_together_create_one_order(api, login, base_url):
    headers = login()
    fill_cart(api, headers, 2001)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, confirmation_id), "APPROVAL_REQUIRED")
    body = {"confirmation_id": confirmation_id, "approve_high_value": True}
    responses = send_together(base_url, headers, "/api/orders", [body] * 2, "orders")
    one_order_and_the_rest_refused(headers, responses)


def test_two_adds_together_both_count(api, login, base_url):
    headers = login()
    body = {"dish_id": "D0001", "quantity": 2}
    responses = send_together(base_url, headers, "/api/cart/items", [body] * 2, "cart_items")
    assert [r.status_code for r in responses] == [200, 200]
    assert quantities(cart(api, headers)) == {"D0001": 4}


def test_two_adds_together_cannot_mix_restaurants(api, login, base_url):
    headers = login()
    bodies = [{"dish_id": menu[0]["id"]} for menu in open_menus()[:2]]
    responses = send_together(base_url, headers, "/api/cart/items", bodies, "cart_items")
    assert Counter(r.status_code for r in responses)[200] == 1
    refused(next(r for r in responses if r.is_error), "DIFFERENT_RESTAURANT")
    assert len(cart(api, headers)["items"]) == 1
