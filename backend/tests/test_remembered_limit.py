"""A price limit the user states once holds until an order is placed or they give a new one."""

import pytest

from tests.conftest import query
from tests.mcp_api import McpApi
from tests.ordering import (
    add,
    basket,
    cart,
    dish_where,
    fill_cart,
    ok,
    open_menus,
    order_count,
    ordered,
    place,
    preview,
    refused,
    save_profile,
    update,
    user_id,
)
from tests.test_confirmation import changed

BOTH = {"approve_over_budget": True, "approve_high_value": True}


@pytest.fixture(params=["rest", "mcp"])
def either(request, api):
    return {"rest": api, "mcp": McpApi(api)}[request.param]


def usable_ids(headers):
    return query(
        "select id from confirmations "
        "where user_id::text = $1 and used_at is null and expires_at > now()",
        user_id(headers),
    )


def over_limit(response, total, limit):
    """The preview was refused because of this limit, and left nothing that can be ordered."""
    error = refused(response, "OVER_MAX_TOTAL")
    assert (error["details"]["total"], error["details"]["max_total"]) == (total, limit)
    assert "confirmation_id" not in response.text


# The limit holds when a later preview leaves it out


@pytest.mark.parametrize("body", [{}, {"max_total": None}], ids=["left-out", "null"])
def test_a_refused_limit_still_counts_when_the_next_preview_leaves_it_out(either, login, body):
    headers = login()
    fill_cart(either, headers, 500)
    over_limit(preview(either, headers, max_total=300), 500, 300)
    over_limit(preview(either, headers, **body), 500, 300)
    assert usable_ids(headers) == []


def test_a_limit_that_was_met_still_counts_after_the_cart_grows(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    ok(preview(either, headers, max_total=500))
    [(first, quantity), *_] = basket(500).items()
    total = ok(update(either, headers, first, quantity=quantity + 1))["total"]
    over_limit(preview(either, headers), total, 500)
    assert usable_ids(headers) == []


def test_a_preview_within_the_remembered_limit_shows_it_and_can_be_ordered(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    ok(preview(either, headers, max_total=500))
    shown = ok(preview(either, headers))
    assert shown["max_total"] == 500
    assert ok(place(either, headers, shown["confirmation_id"]))["total"] == 500


def test_the_limit_holds_for_a_new_cart_from_another_restaurant(either, login):
    headers = login()
    first, second, *_ = open_menus()
    ok(add(either, headers, first[0]["id"]))
    preview(either, headers, max_total=10)
    ok(add(either, headers, second[0]["id"], replace_cart=True))
    over_limit(preview(either, headers), second[0]["price"], 10)


def test_the_limit_holds_after_the_cart_was_emptied(either, login):
    headers = login()
    dish = dish_where(lambda d: True)
    ok(add(either, headers, dish["id"]))
    preview(either, headers, max_total=10)
    ok(update(either, headers, dish["id"], quantity=0))
    ok(add(either, headers, dish["id"]))
    over_limit(preview(either, headers), dish["price"], 10)


def test_a_limit_stated_before_there_is_a_cart_counts(either, login):
    headers = login()
    refused(preview(either, headers, max_total=300), "EMPTY_CART")
    fill_cart(either, headers, 500)
    over_limit(preview(either, headers), 500, 300)


def test_a_limit_counts_even_if_that_preview_failed_for_another_reason(either, login):
    headers = login()
    dish = dish_where(lambda d: "peanut" in d["allergens"])
    ok(add(either, headers, dish["id"]))
    save_profile(either, headers, allergens=["peanut"])
    refused(preview(either, headers, max_total=10), "ALLERGEN_VIOLATION")
    save_profile(either, headers, allergens=[])
    over_limit(preview(either, headers), dish["price"], 10)


def test_zero_is_a_limit(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    over_limit(preview(either, headers, max_total=0), 500, 0)
    over_limit(preview(either, headers), 500, 0)


def test_no_approval_gets_past_a_remembered_limit(either, login):
    headers = login(budget=100)
    fill_cart(either, headers, 2500)
    shown = ok(preview(either, headers, max_total=2500))
    refused(place(either, headers, shown["confirmation_id"], **BOTH), "APPROVAL_REQUIRED")
    [(first, quantity), *_] = basket(2500).items()
    total = ok(update(either, headers, first, quantity=quantity + 1))["total"]
    over_limit(preview(either, headers), total, 2500)
    refused(place(either, headers, shown["confirmation_id"], **BOTH), "CONFIRMATION_EXPIRED")
    assert order_count(headers) == 0


def test_a_price_rise_after_the_preview_cannot_pass_a_remembered_limit(either, login):
    headers = login()
    dish = dish_where(lambda d: True)
    ok(add(either, headers, dish["id"]))
    ok(preview(either, headers, max_total=dish["price"]))
    confirmation_id = ok(preview(either, headers))["confirmation_id"]
    with changed("dishes", dish["id"], "price", dish["price"] + 1):
        over_limit(place(either, headers, confirmation_id), dish["price"] + 1, dish["price"])
    assert order_count(headers) == 0


# The user can change their mind


@pytest.mark.parametrize("new", [500, 800])
def test_a_new_higher_limit_replaces_the_old_one(either, login, new):
    headers = login()
    fill_cart(either, headers, 500)
    over_limit(preview(either, headers, max_total=300), 500, 300)
    assert ok(preview(either, headers, max_total=new))["max_total"] == new
    shown = ok(preview(either, headers))
    assert shown["max_total"] == new
    ok(place(either, headers, shown["confirmation_id"]))


def test_a_new_lower_limit_replaces_the_old_one(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    old_id = ok(preview(either, headers, max_total=800))["confirmation_id"]
    over_limit(preview(either, headers, max_total=400), 500, 400)
    over_limit(preview(either, headers), 500, 400)
    refused(place(either, headers, old_id), "CONFIRMATION_EXPIRED")


@pytest.mark.parametrize("bad", [-1, "cheap", 1_000_001])
def test_a_bad_new_limit_leaves_the_old_one(either, login, bad):
    headers = login()
    fill_cart(either, headers, 500)
    preview(either, headers, max_total=300)
    refused(preview(either, headers, max_total=bad), "INVALID_INPUT")
    over_limit(preview(either, headers), 500, 300)


def test_the_error_says_how_to_change_the_limit(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    preview(either, headers, max_total=300)
    hint = refused(preview(either, headers), "OVER_MAX_TOTAL")["hint"]
    assert "Tell the user" in hint
    assert "max_total" in hint
    assert "only if the user" in hint


# When the limit ends


def test_placing_the_order_ends_the_limit(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    ok(place(either, headers, ok(preview(either, headers, max_total=500))["confirmation_id"]))
    fill_cart(either, headers, 700)
    shown = ok(preview(either, headers))
    assert shown["max_total"] is None
    ok(place(either, headers, shown["confirmation_id"]))


def test_repeating_a_used_id_does_not_end_the_next_limit(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    used_id = ok(preview(either, headers))["confirmation_id"]
    ok(place(either, headers, used_id))
    fill_cart(either, headers, 700)
    preview(either, headers, max_total=600)
    refused(place(either, headers, used_id), "CONFIRMATION_USED")
    over_limit(preview(either, headers), 700, 600)


# Who and what sets it


def test_the_cart_shows_the_limit(either, login):
    headers = login()
    dish = dish_where(lambda d: True)
    assert cart(either, headers)["max_total"] is None
    assert ok(add(either, headers, dish["id"]))["max_total"] is None
    preview(either, headers, max_total=5000)
    assert cart(either, headers)["max_total"] == 5000
    assert ok(add(either, headers, dish["id"]))["max_total"] == 5000
    ok(place(either, headers, ok(preview(either, headers))["confirmation_id"]))
    assert cart(either, headers)["max_total"] is None


def test_someone_who_states_no_limit_has_none(either, login):
    headers = login()
    fill_cart(either, headers, 500)
    assert ok(preview(either, headers))["max_total"] is None
    assert ok(preview(either, headers))["max_total"] is None


def test_the_limit_belongs_to_one_user(either, login):
    careful, other = login(), login()
    fill_cart(either, careful, 500)
    fill_cart(either, other, 500)
    preview(either, careful, max_total=300)
    assert ok(preview(either, other))["max_total"] is None
    over_limit(preview(either, careful), 500, 300)


def test_a_price_filter_in_search_is_not_a_limit_on_the_total(either, login):
    headers = login()
    ok(either.get("/api/restaurants", params={"max_price": 100}, headers=headers))
    fill_cart(either, headers, 500)
    assert ok(preview(either, headers))["max_total"] is None


def test_a_limit_stated_over_mcp_also_counts_over_rest(api, login):
    headers = login()
    fill_cart(api, headers, 500)
    over_limit(preview(McpApi(api), headers, max_total=300), 500, 300)
    over_limit(preview(api, headers), 500, 300)


def test_an_order_without_a_limit_works_as_before(either, login):
    headers = login()
    ordered(either, headers)
    assert order_count(headers) == 1
