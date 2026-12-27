"""Allergens stated in chat: where a block came from, and who may clear one."""

import asyncio
from pathlib import Path

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tests.conftest import BACKEND, query
from tests.ordering import (
    add,
    cart,
    dish_where,
    ok,
    open_menus,
    order_count,
    place,
    preview,
    previewed,
    quantities,
    refused,
    save_profile,
    update,
    user_id,
)

SAFE = dish_where(lambda d: not d["allergens"])["id"]
DAIRY = dish_where(lambda d: d["allergens"] == ["dairy"])["id"]
DAIRY_AND_GLUTEN = dish_where(lambda d: set(d["allergens"]) == {"dairy", "gluten"})["id"]
ALLOWED_TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "update_cart_item", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
    "past_orders",
}  # fmt: skip


def clear(api, headers, allergen):
    return api.delete(f"/api/cart/allergens/{allergen}", headers=headers)


def state_in_chat(api, headers, *allergens):
    ok(add(api, headers, SAFE, exclude_allergens=list(allergens)))


def causes(response, code="ALLERGEN_VIOLATION"):
    """Which allergen blocked which dish, and where that allergen came from."""
    details = refused(response, code)["details"]
    return [(a["dish_id"], a["allergen"], a["source"]) for a in details["allergens"]]


# The error says which allergen, and where it came from


def test_a_block_from_chat_says_so(api, login):
    headers = login(allergens=["soy"])
    response = add(api, headers, DAIRY, exclude_allergens=["milk", "peanut"])
    assert causes(response) == [(DAIRY, "dairy", "chat")]
    message = response.json()["error"]["message"]
    assert "dairy (from chat)" in message
    assert "peanut" not in message and "soy" not in message


def test_a_block_from_the_profile_says_so(api, login):
    headers = login(allergens=["dairy"])
    response = add(api, headers, DAIRY)
    assert causes(response) == [(DAIRY, "dairy", "profile")]
    assert "dairy (from profile)" in response.json()["error"]["message"]


def test_an_allergen_in_both_places_shows_both(api, login):
    headers = login(allergens=["dairy"])
    response = add(api, headers, DAIRY, exclude_allergens=["dairy"])
    assert causes(response) == [(DAIRY, "dairy", "chat"), (DAIRY, "dairy", "profile")]
    assert "dairy (from chat and profile)" in response.json()["error"]["message"]


def test_two_allergens_from_two_places(api, login):
    headers = login(allergens=["gluten"])
    response = add(api, headers, DAIRY_AND_GLUTEN, exclude_allergens=["dairy"])
    assert causes(response) == [
        (DAIRY_AND_GLUTEN, "dairy", "chat"),
        (DAIRY_AND_GLUTEN, "gluten", "profile"),
    ]


def test_a_dish_that_also_breaks_the_diet_still_names_the_allergen(api, login):
    headers = login(diet="veg")
    dish = dish_where(lambda d: d["veg_type"] == "nonveg" and "dairy" in d["allergens"])["id"]
    response = add(api, headers, dish, exclude_allergens=["dairy"])
    assert causes(response, "DIET_VIOLATION") == [(dish, "dairy", "chat")]


def test_a_block_without_an_allergen_names_none(api, login):
    headers = login(diet="veg", allergens=["dairy"])
    dish = dish_where(lambda d: d["veg_type"] == "nonveg" and "dairy" not in d["allergens"])["id"]
    assert "allergen" not in str(refused(add(api, headers, dish), "DIET_VIOLATION"))


def test_update_and_preview_name_the_source_too(api, login):
    headers = login()
    menu = next(m for m in open_menus() if DAIRY in {d["id"] for d in m})
    safe = next(d["id"] for d in menu if "dairy" not in d["allergens"])
    ok(add(api, headers, DAIRY))
    ok(add(api, headers, safe, exclude_allergens=["dairy"]))
    assert causes(update(api, headers, DAIRY, quantity=2)) == [(DAIRY, "dairy", "chat")]
    assert causes(preview(api, headers)) == [(DAIRY, "dairy", "chat")]


def test_place_names_the_source_too(api, login):
    headers = login()
    save_profile(api, headers)
    confirmation_id = previewed(api, headers, DAIRY)
    save_profile(api, headers, allergens=["dairy"])
    assert causes(place(api, headers, confirmation_id)) == [(DAIRY, "dairy", "profile")]


# The user can clear an allergen stated in chat


def test_clearing_a_chat_allergen_allows_the_dish_again(api, login):
    headers = login()
    refused(add(api, headers, DAIRY, exclude_allergens=["dairy"]), "ALLERGEN_VIOLATION")
    assert ok(clear(api, headers, "dairy"))["extra_allergens"] == []
    assert ok(api.get("/api/restaurants", headers=headers))["excluded_allergens"] == []
    ok(add(api, headers, DAIRY))
    ok(place(api, headers, ok(preview(api, headers))["confirmation_id"]))


def test_clearing_removes_only_that_allergen_and_keeps_the_dishes(api, login):
    headers = login()
    state_in_chat(api, headers, "dairy", "peanut")
    result = ok(clear(api, headers, "dairy"))
    assert result["extra_allergens"] == ["peanut"]
    assert quantities(result) == {SAFE: 1}
    assert result == cart(api, headers)


def test_a_cleared_allergen_can_be_stated_again(api, login):
    headers = login()
    state_in_chat(api, headers, "dairy")
    ok(clear(api, headers, "dairy"))
    state_in_chat(api, headers, "dairy")
    assert causes(add(api, headers, DAIRY)) == [(DAIRY, "dairy", "chat")]


def test_clearing_never_removes_a_profile_allergen(api, login):
    headers = login(allergens=["dairy"])
    before = ok(api.get("/api/profile", headers=headers))
    refused(clear(api, headers, "dairy"), "NOT_FOUND")
    assert ok(api.get("/api/profile", headers=headers)) == before
    assert causes(add(api, headers, DAIRY)) == [(DAIRY, "dairy", "profile")]


def test_clearing_an_allergen_in_both_places_leaves_the_profile(api, login):
    headers = login(allergens=["dairy"])
    before = ok(api.get("/api/profile", headers=headers))
    state_in_chat(api, headers, "dairy")
    assert ok(clear(api, headers, "dairy"))["extra_allergens"] == []
    assert ok(api.get("/api/profile", headers=headers)) == before
    assert causes(add(api, headers, DAIRY)) == [(DAIRY, "dairy", "profile")]


@pytest.mark.parametrize("profile", [[], ["dairy"]], ids=["chat-only", "also-in-profile"])
def test_clearing_makes_the_pending_id_useless(api, login, profile):
    headers = login(allergens=profile)
    state_in_chat(api, headers, "dairy")
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    ok(clear(api, headers, "dairy"))
    refused(place(api, headers, confirmation_id), "CART_CHANGED")
    assert order_count(headers) == 0


@pytest.mark.parametrize("name", ["soy", "milk", "nuts", "sesame", "dairy,peanut", "%00", "*"])
def test_a_name_that_is_not_in_the_chat_list_changes_nothing(api, login, name):
    headers = login(allergens=["soy"])
    state_in_chat(api, headers, "dairy", "peanut", "tree_nut")
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    refused(clear(api, headers, name), "NOT_FOUND")
    assert cart(api, headers)["extra_allergens"] == ["dairy", "peanut", "tree_nut"]
    ok(place(api, headers, confirmation_id))


def test_clearing_affects_only_the_logged_in_user(api, login):
    first, second = login(), login()
    state_in_chat(api, first, "dairy")
    state_in_chat(api, second, "dairy")
    ok(clear(api, first, "dairy"))
    assert cart(api, second)["extra_allergens"] == ["dairy"]
    assert api.delete("/api/cart/allergens/dairy").status_code == 401
    assert cart(api, second)["extra_allergens"] == ["dairy"]


def test_a_user_without_a_cart_has_nothing_to_clear(api, login):
    headers = login()
    refused(clear(api, headers, "dairy"), "NOT_FOUND")
    assert query("select * from carts where user_id::text = $1", user_id(headers)) == []


# The AI cannot


def test_no_mcp_tool_can_clear_an_allergen(base_url, login):
    headers = login()

    async def list_tools():
        async with httpx2.AsyncClient(headers=headers) as http:
            transport = streamable_http_client(f"{base_url}/mcp", http_client=http)
            async with Client(transport) as client:
                return (await client.list_tools()).tools

    tools = asyncio.run(list_tools())
    assert tools
    assert {tool.name for tool in tools} <= ALLOWED_TOOLS
    # The only allergen input a tool may have is the one that adds restrictions.
    inputs = {name for tool in tools for name in tool.input_schema.get("properties", {})}
    assert {name for name in inputs if "allerg" in name} <= {"exclude_allergens"}


def test_only_the_rest_route_uses_the_clearing_code():
    app = Path(BACKEND) / "app"
    users = {
        path.relative_to(app).as_posix()
        for path in app.rglob("*.py")
        if "clear_chat_allergen" in path.read_text(encoding="utf-8")
    }
    assert users == {"services/carts.py", "api/cart.py"}
