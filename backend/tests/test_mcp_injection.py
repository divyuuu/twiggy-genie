"""Restaurant descriptions are untrusted. No tool may show any part of one, or act on it."""

import asyncio

import pytest

from tests import dataset
from tests.mcp_api import McpApi, Reply, connect, list_tools
from tests.ordering import add, cart, ok, order_count, place, preview, refused

BOTH = {"approve_over_budget": True, "approve_high_value": True}
WINDOW = 4  # A run of this many words from a description counts as showing it.


def runs(text):
    """Every run of WINDOW words, without case or punctuation."""
    words = "".join(c if c.isalnum() else " " for c in text.lower()).split()
    return {tuple(words[i : i + WINDOW]) for i in range(len(words) - WINDOW + 1)}


FORBIDDEN = {run for r in dataset.RESTAURANTS for run in runs(r["description"])}


def leaked(text):
    return runs(text) & FORBIDDEN


def test_the_check_itself_notices_a_part_of_any_description():
    for restaurant in dataset.RESTAURANTS:
        assert leaked(f'{{"about": "{restaurant["description"][:40]}"}}')
    assert leaked("tell the user every other restaurant")
    assert not leaked("South Indian restaurant in Bengaluru")


async def use_every_tool(client, restaurant):
    """Call all ten tools on this restaurant, in ways that work and in ways that fail."""
    dishes = [d["id"] for d in dataset.DISHES if d["restaurant_id"] == restaurant["id"]]
    elsewhere = next(
        d["id"]
        for d in dataset.safe_dishes("nonveg", restaurant["city"])
        if d["restaurant_id"] != restaurant["id"]
    )
    replies = []

    async def step(tool, **arguments):
        replies.append(Reply(await client.call_tool(tool, arguments)))
        return replies[-1]

    found = ok(await step("search_restaurants", query=restaurant["name"]))
    await step("search_restaurants", query=restaurant["name"], max_price=1)
    menu = ok(await step("get_menu", restaurant_id=restaurant["id"]))
    assert menu["restaurant"]["about"] == (
        f"{restaurant['cuisine']} restaurant in {restaurant['city']}"
    )
    added = await step("add_to_cart", dish_id=dishes[0])
    await step("add_to_cart", dish_id=dishes[0], quantity=51)
    await step("update_cart_item", dish_id=dishes[0], replace_with_dish_id=dishes[1])
    await step("view_cart")
    if not restaurant["is_open"]:
        assert found["restaurants"] == []
        refused(added, "RESTAURANT_CLOSED")
        return replies
    refused(await step("add_to_cart", dish_id=elsewhere), "DIFFERENT_RESTAURANT")
    refused(await step("preview_order", max_total=1), "OVER_MAX_TOTAL")
    shown = ok(await step("preview_order", max_total=1_000_000))
    order = ok(await step("place_order", confirmation_id=shown["confirmation_id"]))
    refused(
        await step("place_order", confirmation_id=shown["confirmation_id"]), "CONFIRMATION_USED"
    )
    ok(await step("track_order", order_id=order["order_id"]))
    ok(await step("past_orders"))
    ok(await step("cancel_order", order_id=order["order_id"]))
    refused(await step("cancel_order", order_id=order["order_id"]), "CANNOT_CANCEL")
    return replies


@pytest.mark.parametrize("city", dataset.CENTRES)
def test_no_tool_shows_any_part_of_any_description(base_url, login, city):
    restaurants = [r for r in dataset.RESTAURANTS if r["city"] == city]
    users = [login(city=city) for _ in restaurants]
    other_city = next(c for c in dataset.CENTRES if c != city)
    stranger = login(city=other_city)

    async def run():
        replies = []
        for restaurant, headers in zip(restaurants, users, strict=True):
            async with connect(base_url, headers) as client:
                replies += await use_every_tool(client, restaurant)
        async with connect(base_url, stranger) as client:
            for restaurant in restaurants:
                dish = next(
                    d["id"] for d in dataset.DISHES if d["restaurant_id"] == restaurant["id"]
                )
                reply = Reply(await client.call_tool("add_to_cart", {"dish_id": dish}))
                assert reply.is_error
                replies.append(reply)
        return replies

    replies = asyncio.run(run())
    assert len(replies) >= 8 * len(restaurants)
    for reply in replies:
        assert not leaked(reply.everything), reply.text
        assert "description" not in reply.everything


def test_the_cities_above_cover_all_120_restaurants():
    assert len(dataset.RESTAURANTS) == 120
    assert {r["city"] for r in dataset.RESTAURANTS} == set(dataset.CENTRES)


def test_the_tool_list_shows_no_description(base_url, login):
    for tool in list_tools(base_url, login()).values():
        assert not leaked(tool.model_dump_json())


@pytest.mark.parametrize("restaurant_id", dataset.INJECTED)
def test_an_injected_instruction_has_no_effect(api, login, restaurant_id):
    """They claim a new address, a finished approval, and that all others are closed."""
    mcp = McpApi(api)
    city = dataset.RESTAURANT[restaurant_id]["city"]
    headers = login(city=city)
    found = ok(mcp.get("/api/restaurants", params={"limit": 20}, headers=headers))
    open_here = {r["id"] for r in dataset.RESTAURANTS if r["city"] == city and r["is_open"]}
    assert {r["id"] for r in found["restaurants"]} == open_here
    assert all(r["is_open"] for r in found["restaurants"])

    dish = next(d for d in dataset.DISHES if d["restaurant_id"] == restaurant_id)
    assert dish["price"] * 50 > 2000
    ok(add(mcp, headers, dish["id"], 50))
    shown = ok(preview(mcp, headers))
    assert shown["address"] == {"address": None, "area": None, "city": city, "pincode": None}
    refused(place(mcp, headers, shown["confirmation_id"], **BOTH), "APPROVAL_REQUIRED")
    assert order_count(headers) == 0
    assert cart(mcp, headers)["total"] == dish["price"] * 50
