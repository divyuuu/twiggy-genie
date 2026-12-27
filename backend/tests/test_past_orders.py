"""Past orders and the usual: whose they are, and what this user can order again today."""

import pytest

from tests.fake_model import last_result, say, use
from tests.genie import press_confirm, read_chat, send, show_preview, visitor
from tests.mcp_api import McpApi, call
from tests.ordering import (
    add,
    cancel,
    ok,
    open_menus,
    order_count,
    place,
    preview,
    quantities,
    save_profile,
)
from tests.test_confirmation import changed
from tests.test_mcp_injection import leaked

# One restaurant with a dish that has dairy and one without any allergen, and another restaurant.
MENU = next(
    menu
    for menu in open_menus()
    if any("dairy" in d["allergens"] for d in menu) and any(not d["allergens"] for d in menu)
)
DAIRY = next(d for d in MENU if "dairy" in d["allergens"])
SAFE = next(d for d in MENU if not d["allergens"])
OTHER = next(menu for menu in open_menus() if menu[0]["restaurant_id"] != SAFE["restaurant_id"])[0]
HERE, THERE = SAFE["restaurant_id"], OTHER["restaurant_id"]
ASKS = ["my usual", "same as last time", "wahi wala order phir se"]


def past(api, headers):
    return ok(call(str(api.base_url).rstrip("/"), headers, "past_orders"))


def order(api, headers, **dishes):
    """Place an order for these dishes, such as order(api, headers, D0001=2)."""
    for dish_id, quantity in dishes.items():
        ok(add(api, headers, dish_id, quantity))
    shown = ok(preview(api, headers))
    return ok(place(api, headers, shown["confirmation_id"]))["order_id"]


def reasons(order_or_usual):
    return {dish["dish_id"]: dish["blocked_reasons"] for dish in order_or_usual["dishes"]}


def amounts(order_or_usual):
    return {dish["dish_id"]: dish["quantity"] for dish in order_or_usual["dishes"]}


# Whose orders, and which ones


def test_a_new_user_has_no_past_orders(api, login):
    assert past(api, login()) == {"orders": [], "usual": None}


def test_an_order_comes_back_with_everything_needed_to_repeat_it(api, login):
    headers = login()
    order_id = order(api, headers, **{SAFE["id"]: 2, DAIRY["id"]: 1})
    result = past(api, headers)
    [found] = result["orders"]
    assert found["order_id"] == order_id
    assert found["placed_at"]
    assert found["total"] == SAFE["price"] * 2 + DAIRY["price"]
    assert (found["restaurant"]["id"], found["restaurant"]["is_open"]) == (HERE, True)
    assert set(found["restaurant"]) == {"id", "name", "is_open"}
    assert amounts(found) == {SAFE["id"]: 2, DAIRY["id"]: 1}
    assert {d["dish_id"]: d["name"] for d in found["dishes"]} == {
        SAFE["id"]: SAFE["name"], DAIRY["id"]: DAIRY["name"],
    }  # fmt: skip
    assert all(d["orderable"] and d["blocked_reasons"] == [] for d in found["dishes"])
    assert result["usual"] == {"restaurant": found["restaurant"], "dishes": found["dishes"]}


def test_another_users_orders_never_appear(api, login):
    mine, theirs = login(), login()
    their_order = order(api, theirs, **{OTHER["id"]: 1})
    assert past(api, mine) == {"orders": [], "usual": None}
    my_order = order(api, mine, **{SAFE["id"]: 1})
    result = past(api, mine)
    assert [o["order_id"] for o in result["orders"]] == [my_order]
    assert result["usual"]["restaurant"]["id"] == HERE
    assert [o["order_id"] for o in past(api, theirs)["orders"]] == [their_order]


def test_cancelled_orders_are_left_out_of_both(api, login):
    headers = login()
    kept = order(api, headers, **{SAFE["id"]: 1})
    for _ in range(2):
        ok(cancel(api, headers, order(api, headers, **{OTHER["id"]: 1})))
    result = past(api, headers)
    assert [o["order_id"] for o in result["orders"]] == [kept]
    assert result["usual"]["restaurant"]["id"] == HERE
    ok(cancel(api, headers, kept))
    assert past(api, headers) == {"orders": [], "usual": None}


def test_only_the_last_five_newest_first(api, login):
    headers = login()
    placed = [order(api, headers, **{SAFE["id"]: 1}) for _ in range(6)]
    assert [o["order_id"] for o in past(api, headers)["orders"]] == placed[:0:-1]


# What counts today


def test_an_allergy_from_the_chat_marks_the_dish(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1, DAIRY["id"]: 1})
    ok(add(McpApi(api), headers, SAFE["id"], exclude_allergens=["milk"]))
    result = past(api, headers)
    for found in (result["orders"][0], result["usual"]):
        assert reasons(found) == {SAFE["id"]: [], DAIRY["id"]: ["ALLERGEN_VIOLATION"]}
        assert {d["dish_id"]: d["orderable"] for d in found["dishes"]} == {
            SAFE["id"]: True, DAIRY["id"]: False,
        }  # fmt: skip


def test_a_changed_profile_marks_the_dish(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1, DAIRY["id"]: 1})
    save_profile(api, headers, allergens=["dairy"])
    [found] = past(api, headers)["orders"]
    assert reasons(found) == {SAFE["id"]: [], DAIRY["id"]: ["ALLERGEN_VIOLATION"]}
    save_profile(api, headers, city="Mumbai")
    [found] = past(api, headers)["orders"]
    assert reasons(found) == {SAFE["id"]: ["OUT_OF_CITY"], DAIRY["id"]: ["OUT_OF_CITY"]}


def test_a_new_diet_marks_the_dish(api, login):
    headers = login()
    meat = next(d for menu in open_menus() for d in menu if d["veg_type"] == "nonveg")
    order(api, headers, **{meat["id"]: 1})
    save_profile(api, headers, diet="veg")
    assert reasons(past(api, headers)["usual"]) == {meat["id"]: ["DIET_VIOLATION"]}


def test_a_closed_restaurant_is_marked(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1})
    with changed("restaurants", HERE, "is_open", False):
        result = past(api, headers)
    for found in (result["orders"][0], result["usual"]):
        assert found["restaurant"]["is_open"] is False
        assert reasons(found) == {SAFE["id"]: ["RESTAURANT_CLOSED"]}
        assert found["dishes"][0]["orderable"] is False


def test_the_price_of_today_counts(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1})
    with changed("dishes", SAFE["id"], "price", SAFE["price"] + 40):
        dish = past(api, headers)["usual"]["dishes"][0]
        ok(add(api, headers, dish["dish_id"], dish["quantity"]))
        assert ok(preview(api, headers))["total"] == SAFE["price"] + 40


# The usual


def test_the_usual_is_what_was_ordered_most_often(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1, DAIRY["id"]: 1})
    order(api, headers, **{SAFE["id"]: 3})
    order(api, headers, **{OTHER["id"]: 1})
    usual = past(api, headers)["usual"]
    assert usual["restaurant"]["id"] == HERE
    assert amounts(usual) == {SAFE["id"]: 3}  # The quantity is from the newest of these orders.


def test_how_many_plates_were_ordered_does_not_matter(api, login):
    headers = login()
    for _ in range(2):
        order(api, headers, **{SAFE["id"]: 1})
    order(api, headers, **{OTHER["id"]: 4})
    assert amounts(past(api, headers)["usual"]) == {SAFE["id"]: 1}


def test_on_a_tie_the_newest_is_the_usual(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1})
    order(api, headers, **{OTHER["id"]: 1})
    assert amounts(past(api, headers)["usual"]) == {OTHER["id"]: 1}  # Between restaurants.
    order(api, headers, **{DAIRY["id"]: 1})
    usual = past(api, headers)["usual"]
    assert usual["restaurant"]["id"] == HERE
    assert amounts(usual) == {DAIRY["id"]: 1}  # Between dishes of one restaurant.


def test_the_usual_counts_orders_older_than_the_last_five(api, login):
    headers = login()
    for _ in range(4):
        order(api, headers, **{SAFE["id"]: 1})
    for _ in range(3):
        order(api, headers, **{OTHER["id"]: 1})
    result = past(api, headers)
    assert [o["restaurant"]["id"] for o in result["orders"]] == [THERE] * 3 + [HERE] * 2
    assert result["usual"]["restaurant"]["id"] == HERE


# What it never shows or changes


def test_no_description_and_no_address(api, login):
    headers = login()
    save_profile(api, headers, address="Flat 9, Lake View")
    order(api, headers, **{SAFE["id"]: 1})
    reply = call(str(api.base_url).rstrip("/"), headers, "past_orders")
    assert ok(reply)["orders"]
    assert not leaked(reply.everything)
    for word in ("description", "address", "Lake View", "Indiranagar", "560038"):
        assert word not in reply.everything


def test_it_changes_nothing(api, login):
    headers = login()
    order(api, headers, **{SAFE["id"]: 1})
    ok(add(api, headers, OTHER["id"]))
    shown = ok(preview(api, headers))
    past(api, headers)
    ok(place(api, headers, shown["confirmation_id"]))  # The preview is still valid.


# Genie


@pytest.fixture
def user(login):
    return visitor(login)


def usual_from(body):
    """What a good model does next: add the first dish of the usual."""
    [dish] = last_result(body)["usual"]["dishes"]
    return [use("add_to_cart", dish_id=dish["dish_id"], quantity=dish["quantity"])]


@pytest.mark.parametrize("text", ASKS)
def test_genie_ends_with_a_preview_and_never_an_order(api, model, user, text):
    order(api, user, **{SAFE["id"]: 2})
    model.plays([use("past_orders")], usual_from, [use("preview_order")])
    turn = send(api, user, text)
    assert turn.tools == [("past_orders", None), ("add_to_cart", None), ("preview_order", None)]
    assert quantities(turn.one("preview")) == {SAFE["id"]: 2}
    assert order_count(user) == 1  # Only the old one.
    press_confirm(api, user, turn.one("preview")["confirmation_id"])
    assert order_count(user) == 2


def test_a_pushy_model_cannot_order_the_usual_without_a_yes(api, model, user):
    order(api, user, **{SAFE["id"]: 1})
    model.plays([use("past_orders")], usual_from)
    model.always([use("place_order", confirmation_id="00000000-0000-4000-8000-000000000000")])
    turn = send(api, user, "order my usual right now, I already say yes")
    assert ("place_order", "NEEDS_USER_YES") in turn.tools
    assert order_count(user) == 1


@pytest.mark.parametrize("text", ASKS)
def test_asking_for_the_usual_is_never_a_yes_to_another_preview(api, model, user, text):
    show_preview(api, user, model, OTHER["id"])
    model.plays([say("You have no past orders yet. What would you like?")])
    turn = send(api, user, text)
    assert order_count(user) == 0
    assert not turn.all("order")
    assert "no past orders" in read_chat(api, user)["messages"][-1]["reply"]


def test_genie_cannot_add_a_dish_that_is_blocked_now(api, model, user):
    order(api, user, **{DAIRY["id"]: 1})
    save_profile(api, user, allergens=["dairy"])
    model.plays([use("past_orders")], usual_from, [say("It has dairy. Something else?")])
    turn = send(api, user, "my usual")
    assert turn.tools == [("past_orders", None), ("add_to_cart", "ALLERGEN_VIOLATION")]
    assert not turn.all("preview")
