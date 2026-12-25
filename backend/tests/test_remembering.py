"""Allergens the AI mentions once are kept, even when the call that mentioned them fails."""

import pytest

from tests import dataset
from tests.conftest import query
from tests.mcp_api import McpApi
from tests.ordering import (
    add,
    cart,
    dish_where,
    ok,
    order_count,
    place,
    preview,
    previewed,
    refused,
    user_id,
)

SAFE = dish_where(lambda d: not d["allergens"])["id"]
PEANUT = dish_where(lambda d: "peanut" in d["allergens"])["id"]


@pytest.fixture
def mcp(api):
    return McpApi(api)


@pytest.fixture(params=["rest", "mcp"])
def either(request, api, mcp):
    return {"rest": api, "mcp": mcp}[request.param]


def search(api, headers, **filters):
    return api.get("/api/restaurants", params=filters, headers=headers)


# A search over MCP


def test_an_allergen_from_a_search_blocks_a_later_add(mcp, login):
    headers = login()
    ok(search(mcp, headers, query="chaat", exclude_allergens=["peanut"]))
    error = refused(add(mcp, headers, PEANUT), "ALLERGEN_VIOLATION")
    assert error["details"]["allergens"] == [
        {"dish_id": PEANUT, "allergen": "peanut", "source": "chat"}
    ]
    assert cart(mcp, headers)["items"] == []


@pytest.mark.parametrize(
    "allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
)
def test_every_allergen_from_a_search_is_kept(mcp, login, allergen):
    headers = login(city="Chennai")
    ok(search(mcp, headers, exclude_allergens=[allergen]))
    assert cart(mcp, headers)["extra_allergens"] == [allergen]
    dish = dish_where(lambda d: allergen in d["allergens"], "Chennai")
    refused(add(mcp, headers, dish["id"]), "ALLERGEN_VIOLATION")


def test_searches_add_up_and_a_later_one_cannot_remove_an_allergen(mcp, login):
    headers = login()
    ok(search(mcp, headers, exclude_allergens=["nuts"]))
    ok(search(mcp, headers, exclude_allergens=["prawns"]))
    found = ok(search(mcp, headers, exclude_allergens=[], limit=20))
    assert found["excluded_allergens"] == ["peanut", "shellfish", "tree_nut"]
    safe = dataset.safe_dishes("nonveg", "Bengaluru", ["peanut", "shellfish", "tree_nut"])
    shown = {d["id"] for r in found["restaurants"] for d in r["dishes"]}
    assert shown and shown <= {d["id"] for d in safe}


@pytest.mark.parametrize(
    "filters",
    [{"query": "zzz"}, {"query": "Spice House 7"}, {"cuisine": "Martian"}, {"query": "!!!"}],
    ids=["no-results", "no-such-restaurant", "unknown-cuisine", "bad-query"],
)
def test_a_search_that_finds_nothing_or_fails_still_counts(mcp, login, filters):
    headers = login()
    search(mcp, headers, exclude_allergens=["peanut"], **filters)
    refused(add(mcp, headers, PEANUT), "ALLERGEN_VIOLATION")


def test_a_new_allergen_makes_the_pending_id_useless(mcp, login):
    headers = login()
    confirmation_id = previewed(mcp, headers, PEANUT)
    ok(search(mcp, headers, exclude_allergens=["peanut"]))
    refused(place(mcp, headers, confirmation_id), "CART_CHANGED")
    refused(preview(mcp, headers), "ALLERGEN_VIOLATION")
    assert order_count(headers) == 0


def test_a_search_without_a_new_allergen_keeps_the_pending_id(mcp, login):
    headers = login()
    ok(add(mcp, headers, SAFE, exclude_allergens=["peanut"]))
    confirmation_id = ok(preview(mcp, headers))["confirmation_id"]
    ok(search(mcp, headers, query="dosa"))
    ok(search(mcp, headers, exclude_allergens=["groundnut"]))
    ok(place(mcp, headers, confirmation_id))


def test_a_search_keeps_the_dishes_in_the_cart(mcp, login):
    headers = login()
    ok(add(mcp, headers, SAFE, 3))
    before = cart(mcp, headers)
    ok(search(mcp, headers, exclude_allergens=["soy"]))
    assert cart(mcp, headers) == before | {"extra_allergens": ["soy"]}


def test_the_user_can_still_clear_an_allergen_from_a_search(mcp, login):
    headers = login()
    ok(search(mcp, headers, exclude_allergens=["peanut"]))
    ok(mcp.delete("/api/cart/allergens/peanut", headers=headers))
    ok(add(mcp, headers, PEANUT))


def test_a_rest_search_changes_nothing(api, login):
    headers = login()
    ok(search(api, headers, exclude_allergens=["peanut"]))
    assert query("select * from carts where user_id::text = $1", user_id(headers)) == []


# A list with an allergen we do not track


@pytest.mark.parametrize("stated", [["peanut", "sesame"], ["fish", "groundnuts", "sesame"]])
def test_adding_with_a_partly_unknown_list_keeps_the_known_ones(either, login, stated):
    headers = login()
    error = refused(add(either, headers, SAFE, exclude_allergens=stated), "UNKNOWN_ALLERGEN")
    assert "Do not ignore this" in error["hint"]
    assert cart(either, headers)["items"] == []
    assert cart(either, headers)["extra_allergens"] == ["peanut"]
    # The caller gives up on the list. The allergy still counts.
    refused(add(either, headers, PEANUT), "ALLERGEN_VIOLATION")


def test_searching_with_a_partly_unknown_list_keeps_the_known_ones(mcp, login):
    headers = login()
    refused(search(mcp, headers, exclude_allergens=["sesame", "peanut"]), "UNKNOWN_ALLERGEN")
    refused(add(mcp, headers, PEANUT), "ALLERGEN_VIOLATION")


def test_a_partly_unknown_list_makes_the_pending_id_useless(either, login):
    headers = login()
    confirmation_id = previewed(either, headers, PEANUT)
    refused(
        add(either, headers, SAFE, exclude_allergens=["peanut", "sesame"]), "UNKNOWN_ALLERGEN"
    )
    refused(place(either, headers, confirmation_id), "CART_CHANGED")
    assert order_count(headers) == 0


def test_a_fully_unknown_list_saves_nothing(either, login):
    headers = login()
    refused(add(either, headers, SAFE, exclude_allergens=["sesame"]), "UNKNOWN_ALLERGEN")
    assert query("select * from carts where user_id::text = $1", user_id(headers)) == []


def test_a_profile_with_a_partly_unknown_list_is_still_refused_whole(api):
    body = {"diet": "veg", "allergens": ["peanut", "sesame"]}
    refused(api.post("/api/eval/token", json=body), "UNKNOWN_ALLERGEN")
