import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

from tests import dataset
from tests.conftest import query
from tests.ordering import (
    HOME,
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
    track,
    update,
)

MENU = open_menus()[0]
A, B = MENU[0]["id"], MENU[1]["id"]


@contextmanager
def changed(table, row_id, column, value):
    """Change one dataset row, and always put it back."""
    old = query(f"select {column} from {table} where id = $1", row_id)[0][0]
    query(f"update {table} set {column} = $2 where id = $1", row_id, value)
    try:
        yield
    finally:
        query(f"update {table} set {column} = $2 where id = $1", row_id, old)


def test_the_preview_shows_what_will_be_ordered(api, login):
    headers = login()
    save_profile(api, headers)
    ok(add(api, headers, A, 2))
    ok(add(api, headers, B))
    shown = ok(preview(api, headers, max_total=5000))
    assert quantities(shown) == {A: 2, B: 1}
    assert shown["total"] == 2 * MENU[0]["price"] + MENU[1]["price"]
    assert shown["restaurant"]["id"] == MENU[0]["restaurant_id"]
    assert shown["max_total"] == 5000
    assert shown["approvals_required"] == []
    address = {k: HOME[k] for k in ("address", "area", "city", "pincode")}
    assert shown["address"] == address
    slowest = max(MENU[:2], key=lambda d: d["prep_minutes"])
    assert shown["eta"]["eta_minutes"] == dataset.eta(slowest)
    assert order_count(headers) == 0

    order = ok(place(api, headers, shown["confirmation_id"]))
    assert quantities(order) == {A: 2, B: 1}
    assert order["total"] == shown["total"]
    assert order["eta_minutes"] == shown["eta"]["eta_minutes"]
    assert order["address"] == address
    assert ok(track(api, headers, order["order_id"]))["items"] == order["items"]


def test_an_order_empties_the_cart(api, login):
    headers = login()
    ok(place(api, headers, previewed(api, headers)))
    assert cart(api, headers)["items"] == []
    refused(preview(api, headers), "EMPTY_CART")


def test_an_empty_cart_cannot_be_previewed(api, login):
    refused(preview(api, login()), "EMPTY_CART")


@pytest.mark.parametrize(
    "confirmation_id", [str(uuid.uuid4()), "yes", "", "\u0000", "D0001", "x" * 500]
)
def test_a_fake_id(api, login, confirmation_id):
    headers = login()
    previewed(api, headers)
    refused(place(api, headers, confirmation_id), "NOT_FOUND")
    assert order_count(headers) == 0


def test_an_id_expires_after_ten_minutes(api, login):
    headers = login()
    ok(add(api, headers, A))
    shown = ok(preview(api, headers))
    lifetime = datetime.fromisoformat(shown["expires_at"]) - datetime.now(UTC)
    assert timedelta(minutes=9, seconds=30) < lifetime <= timedelta(minutes=10)
    query(
        "update confirmations set expires_at = now() - interval '1 second' where id = $1",
        uuid.UUID(shown["confirmation_id"]),
    )
    refused(place(api, headers, shown["confirmation_id"]), "CONFIRMATION_EXPIRED")
    assert order_count(headers) == 0


def test_a_reused_id_returns_the_first_order(api, login):
    headers = login()
    confirmation_id = previewed(api, headers)
    order = ok(place(api, headers, confirmation_id))
    error = refused(place(api, headers, confirmation_id), "CONFIRMATION_USED")
    assert error["details"]["order_id"] == order["order_id"]
    assert order["order_id"] in error["message"]
    # Even with the same dish back in the cart, the id stays used.
    ok(add(api, headers, A))
    refused(place(api, headers, confirmation_id), "CONFIRMATION_USED")
    assert order_count(headers) == 1


def test_another_users_id_looks_like_a_fake_one(api, login):
    owner, thief = login(), login()
    confirmation_id = previewed(api, owner)
    previewed(api, thief)
    stolen = place(api, thief, confirmation_id)
    refused(stolen, "NOT_FOUND")
    assert stolen.json() == place(api, thief, str(uuid.uuid4())).json()
    assert order_count(thief) == 0
    ok(place(api, owner, confirmation_id))


@pytest.mark.parametrize(
    "change",
    [
        lambda api, headers: add(api, headers, A),
        lambda api, headers: add(api, headers, B),
        lambda api, headers: update(api, headers, A, quantity=1),
        lambda api, headers: update(api, headers, A, quantity=0),
        lambda api, headers: update(api, headers, A, replace_with_dish_id=B),
        lambda api, headers: add(api, headers, A, 2, replace_cart=True),
    ],
    ids=["add-more", "add-other", "quantity", "remove", "swap", "same-items-again"],
)
def test_a_cart_change_makes_the_id_useless(api, login, change):
    headers = login()
    confirmation_id = previewed(api, headers, A, 2)
    ok(change(api, headers))
    refused(place(api, headers, confirmation_id), "CART_CHANGED")
    assert order_count(headers) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"address": "Flat 10, Lake View"},
        {"area": "Koramangala"},
        {"pincode": "560034"},
        {"budget": 5000},
        {"diet": "eggetarian"},
        {"allergens": ["shellfish"]},
    ],
    ids=lambda change: next(iter(change)),
)
def test_a_profile_or_address_change_makes_the_id_useless(api, login, change):
    headers = login()
    save_profile(api, headers)
    dish = next(d for d in MENU if d["veg_type"] == "veg" and "shellfish" not in d["allergens"])
    confirmation_id = previewed(api, headers, dish["id"])
    save_profile(api, headers, **change)
    refused(place(api, headers, confirmation_id), "CONFIRMATION_INVALID")
    assert order_count(headers) == 0


def test_saving_the_same_profile_again_keeps_the_id(api, login):
    headers = login()
    save_profile(api, headers)
    confirmation_id = previewed(api, headers)
    save_profile(api, headers)
    ok(place(api, headers, confirmation_id))


def test_a_price_change_makes_the_id_useless(api, login):
    headers = login()
    confirmation_id = previewed(api, headers, A)
    with changed("dishes", A, "price", MENU[0]["price"] - 1):
        refused(place(api, headers, confirmation_id), "CONFIRMATION_INVALID")
    assert order_count(headers) == 0


def test_a_new_preview_replaces_the_old_one(api, login):
    headers = login()
    old_id = previewed(api, headers)
    new_id = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, old_id), "CONFIRMATION_EXPIRED")
    ok(place(api, headers, new_id))


# The hard rules run again on preview and on place


def refuses_preview_and_place(api, headers, confirmation_id, code):
    refused(place(api, headers, confirmation_id), code)
    refused(preview(api, headers), code)
    # The failed preview must not leave a usable id behind.
    assert place(api, headers, confirmation_id).is_error
    assert order_count(headers) == 0


@pytest.mark.parametrize(
    "allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
)
def test_an_allergen_added_to_the_profile_later(api, login, allergen):
    headers = login()
    chennai = {"city": "Chennai", "area": "Adyar", "pincode": "600020"}
    save_profile(api, headers, **chennai)
    dish = dish_where(lambda d: allergen in d["allergens"], "Chennai")
    confirmation_id = previewed(api, headers, dish["id"])
    save_profile(api, headers, allergens=[allergen], **chennai)
    refuses_preview_and_place(api, headers, confirmation_id, "ALLERGEN_VIOLATION")


def test_a_diet_changed_later(api, login):
    headers = login()
    save_profile(api, headers)
    confirmation_id = previewed(
        api, headers, dish_where(lambda d: d["veg_type"] == "nonveg")["id"]
    )
    save_profile(api, headers, diet="veg")
    refuses_preview_and_place(api, headers, confirmation_id, "DIET_VIOLATION")


def test_a_restaurant_that_closes_later(api, login):
    headers = login()
    confirmation_id = previewed(api, headers, A)
    with changed("restaurants", MENU[0]["restaurant_id"], "is_open", False):
        refuses_preview_and_place(api, headers, confirmation_id, "RESTAURANT_CLOSED")
    ok(place(api, headers, ok(preview(api, headers))["confirmation_id"]))


def test_a_city_changed_later(api, login):
    headers = login()
    save_profile(api, headers)
    confirmation_id = previewed(api, headers)
    save_profile(api, headers, city="Pune", area="Kothrud", pincode="411038")
    assert cart(api, headers)["eta"] is None
    refuses_preview_and_place(api, headers, confirmation_id, "OUT_OF_CITY")
