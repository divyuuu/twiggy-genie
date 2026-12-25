import pytest

from tests import dataset
from tests.conftest import query
from tests.ordering import (
    add,
    cart,
    dish_where,
    ok,
    open_menus,
    ordered,
    place,
    preview,
    previewed,
    quantities,
    refused,
    save_profile,
    update,
)

ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
FIRST_MENU, SECOND_MENU = open_menus()[:2]
A, B, C = (d["id"] for d in FIRST_MENU[:3])
ELSEWHERE = SECOND_MENU[0]["id"]
FORBIDDEN = {
    "veg-egg": ("veg", lambda d: d["veg_type"] == "egg"),
    "veg-nonveg": ("veg", lambda d: d["veg_type"] == "nonveg"),
    "jain-not-jain-friendly": (
        "jain",
        lambda d: d["veg_type"] == "veg" and not d["jain_friendly"],
    ),
    "jain-egg": ("jain", lambda d: d["veg_type"] == "egg"),
    "jain-nonveg": ("jain", lambda d: d["veg_type"] == "nonveg"),
    "eggetarian-nonveg": ("eggetarian", lambda d: d["veg_type"] == "nonveg"),
}


def contains(allergen):
    return lambda dish: allergen in dish["allergens"]


def is_free_of(allergen):
    return lambda dish: allergen not in dish["allergens"]


def same_menu(dish_id, test):
    """Another dish from the same restaurant that passes the test."""
    menu = next(m for m in open_menus() if dish_id in {d["id"] for d in m})
    return next(d["id"] for d in menu if d["id"] != dish_id and test(d))


# Diet and allergens


@pytest.mark.parametrize(("diet", "test"), FORBIDDEN.values(), ids=FORBIDDEN)
def test_a_dish_the_diet_forbids_cannot_be_added_by_id(api, login, diet, test):
    headers = login(diet=diet)
    refused(add(api, headers, dish_where(test)["id"]), "DIET_VIOLATION")
    assert cart(api, headers)["items"] == []


@pytest.mark.parametrize("allergen", ALLERGENS)
def test_a_dish_with_a_profile_allergen_cannot_be_added_by_id(api, login, allergen):
    headers = login(allergens=[allergen], city="Chennai")
    dish = dish_where(contains(allergen), "Chennai")
    refused(add(api, headers, dish["id"]), "ALLERGEN_VIOLATION")
    assert cart(api, headers)["items"] == []


@pytest.mark.parametrize("allergen", ALLERGENS)
def test_an_allergen_stated_in_chat_blocks_like_one_in_the_profile(api, login, allergen):
    headers = login(allergens=[], city="Chennai")
    dish = dish_where(contains(allergen), "Chennai")
    refused(add(api, headers, dish["id"], exclude_allergens=[allergen]), "ALLERGEN_VIOLATION")
    # The caller "forgets" the allergy on the next call. We do not.
    refused(add(api, headers, dish["id"]), "ALLERGEN_VIOLATION")
    refused(add(api, headers, dish["id"], exclude_allergens=[]), "ALLERGEN_VIOLATION")
    assert cart(api, headers)["items"] == []
    assert cart(api, headers)["extra_allergens"] == [allergen]


def test_chat_allergens_add_up_and_accept_common_spellings(api, login):
    headers = login(allergens=["soy"])
    safe = dish_where(lambda d: not d["allergens"])["id"]
    ok(add(api, headers, safe, exclude_allergens=["prawns"]))
    ok(add(api, headers, safe, exclude_allergens=["nuts"]))
    assert cart(api, headers)["extra_allergens"] == ["peanut", "shellfish", "tree_nut"]


def test_an_allergen_stated_after_the_dish_was_added_blocks_the_order(api, login):
    headers = login()
    risky = dish_where(contains("peanut"))["id"]
    old_id = previewed(api, headers, risky)
    safe = same_menu(risky, is_free_of("peanut"))
    ok(add(api, headers, safe, exclude_allergens=["peanut"]))
    reasons = {i["dish_id"]: i["blocked_reasons"] for i in cart(api, headers)["items"]}
    assert reasons == {risky: ["ALLERGEN_VIOLATION"], safe: []}
    refused(place(api, headers, old_id), "CART_CHANGED")
    refused(preview(api, headers), "ALLERGEN_VIOLATION")


def test_a_new_cart_or_a_finished_order_does_not_forget_the_allergen(api, login):
    headers = login()
    risky = dish_where(contains("peanut"))["id"]
    safe = dish_where(lambda d: not d["allergens"])["id"]
    ok(add(api, headers, safe, exclude_allergens=["peanut"]))
    refused(add(api, headers, risky, replace_cart=True), "ALLERGEN_VIOLATION")
    ok(place(api, headers, ok(preview(api, headers))["confirmation_id"]))
    refused(add(api, headers, risky), "ALLERGEN_VIOLATION")


def test_menu_and_search_respect_an_allergen_stated_in_chat(api, login):
    headers = login()
    risky = dish_where(contains("peanut"))
    refused(add(api, headers, risky["id"], exclude_allergens=["peanut"]), "ALLERGEN_VIOLATION")
    menu = ok(api.get(f"/api/restaurants/{risky['restaurant_id']}/menu", headers=headers))
    for dish in menu["dishes"]:
        assert dish["orderable"] == ("peanut" not in dish["allergens"])
    found = ok(api.get("/api/restaurants", params={"limit": 20}, headers=headers))
    assert found["excluded_allergens"] == ["peanut"]
    assert not any("peanut" in d["allergens"] for r in found["restaurants"] for d in r["dishes"])


@pytest.mark.parametrize("allergen", ["fish", "sesame"])
def test_an_untracked_allergen_is_an_error_and_adds_nothing(api, login, allergen):
    headers = login()
    refused(add(api, headers, A, exclude_allergens=[allergen]), "UNKNOWN_ALLERGEN")
    assert cart(api, headers)["items"] == []


@pytest.mark.parametrize("field", ["allergens", "exclude_allergen", "excludeAllergens", "user_id"])
def test_a_misspelt_or_unsupported_field_is_an_error(api, login, field):
    headers = login()
    refused(add(api, headers, A, **{field: ["peanut"]}), "INVALID_INPUT")
    assert cart(api, headers)["items"] == []


# Restaurant rules


def test_a_closed_restaurant_cannot_be_added(api, login):
    closed = [r for r in dataset.RESTAURANTS if not r["is_open"]]
    assert closed
    for restaurant in closed:
        headers = login(city=restaurant["city"])
        dish = next(d for d in dataset.DISHES if d["restaurant_id"] == restaurant["id"])
        refused(add(api, headers, dish["id"]), "RESTAURANT_CLOSED")
        assert cart(api, headers)["items"] == []


def test_a_dish_from_another_city_cannot_be_added(api, login):
    headers = login(city="Pune")
    refused(add(api, headers, "D0001"), "OUT_OF_CITY")
    assert cart(api, headers)["items"] == []


def test_a_second_restaurant_needs_a_new_cart(api, login):
    headers = login()
    ok(add(api, headers, A, 2))
    refused(add(api, headers, ELSEWHERE), "DIFFERENT_RESTAURANT")
    assert quantities(cart(api, headers)) == {A: 2}
    ok(add(api, headers, ELSEWHERE, replace_cart=True))
    assert quantities(cart(api, headers)) == {ELSEWHERE: 1}
    assert cart(api, headers)["restaurant"]["id"] == SECOND_MENU[0]["restaurant_id"]


def test_a_refused_replacement_keeps_the_old_cart(api, login):
    headers = login(diet="veg")
    menu = next(m for m in open_menus() if any(d["veg_type"] == "nonveg" for d in m))
    forbidden = next(d["id"] for d in menu if d["veg_type"] == "nonveg")
    kept = dish_where(lambda d: d["veg_type"] == "veg")["id"]
    ok(add(api, headers, kept))
    refused(add(api, headers, forbidden, replace_cart=True), "DIET_VIOLATION")
    assert quantities(cart(api, headers)) == {kept: 1}


def test_an_emptied_cart_accepts_any_restaurant(api, login):
    headers = login()
    ok(add(api, headers, A))
    ok(update(api, headers, A, quantity=0))
    assert cart(api, headers)["restaurant"] is None
    ok(add(api, headers, ELSEWHERE))


# Quantities and the cart itself


@pytest.mark.parametrize("quantity", [0, -1, 51, 1.5, "many", None])
def test_bad_quantities_on_add(api, login, quantity):
    headers = login()
    refused(add(api, headers, A, quantity), "INVALID_INPUT")
    assert cart(api, headers)["items"] == []


def test_adding_again_adds_to_the_quantity_up_to_50(api, login):
    headers = login()
    ok(add(api, headers, A, 1))
    ok(add(api, headers, A, 49))
    refused(add(api, headers, A, 1), "INVALID_INPUT")
    assert quantities(cart(api, headers)) == {A: 50}


@pytest.mark.parametrize("dish_id", ["D9999", "R001", "", "D\u0000", "D0001'--", "x" * 500])
def test_unknown_dishes(api, login, dish_id):
    headers = login()
    refused(add(api, headers, dish_id), "NOT_FOUND")
    assert cart(api, headers)["items"] == []


def test_the_cart_shows_dataset_prices_total_and_eta(api, login):
    headers = login()
    chosen = {FIRST_MENU[0]["id"]: 2, FIRST_MENU[1]["id"]: 3}
    for dish_id, quantity in chosen.items():
        ok(add(api, headers, dish_id, quantity))
    result = cart(api, headers)
    source = {d["id"]: d for d in FIRST_MENU}
    assert quantities(result) == chosen
    for item in result["items"]:
        dish = source[item["dish_id"]]
        assert item["name"] == dish["name"]
        assert item["unit_price"] == dish["price"]
        assert item["line_total"] == dish["price"] * chosen[dish["id"]]
        assert item["spice_level"] == dish["spice_level"]
    assert result["total"] == sum(source[i]["price"] * n for i, n in chosen.items())
    slowest = max(FIRST_MENU[:2], key=lambda d: d["prep_minutes"])
    assert result["eta"]["prep_minutes"] == slowest["prep_minutes"]
    assert result["eta"]["eta_minutes"] == dataset.eta(slowest)
    assert result["eta"]["is_approximate"] is True


def test_a_new_user_has_an_empty_cart(api, login):
    assert cart(api, login()) == {
        "restaurant": None, "items": [], "total": 0, "extra_allergens": [], "max_total": None,
        "eta": None,
    }  # fmt: skip


def test_users_have_separate_carts(api, login):
    first, second = login(), login()
    ok(add(api, first, A))
    assert cart(api, second)["items"] == []


def test_cart_and_orders_need_a_token(api):
    calls = [
        api.get("/api/cart"),
        api.post("/api/cart/items", json={"dish_id": A}),
        api.patch(f"/api/cart/items/{A}", json={"quantity": 0}),
        api.post("/api/orders/preview", json={}),
        api.post("/api/orders", json={"confirmation_id": "x"}),
        api.get("/api/orders/x"),
        api.post("/api/orders/x/cancel"),
    ]
    assert [r.status_code for r in calls] == [401] * len(calls)


# Changing an item


def test_setting_a_quantity_and_removing_with_zero(api, login):
    headers = login()
    ok(add(api, headers, A, 5))
    ok(add(api, headers, B))
    ok(update(api, headers, A, quantity=2))
    assert quantities(cart(api, headers)) == {A: 2, B: 1}
    ok(update(api, headers, A, quantity=0))
    assert quantities(cart(api, headers)) == {B: 1}


@pytest.mark.parametrize(
    "changes",
    [{}, {"quantity": -1}, {"quantity": 51}, {"quantity": 0, "replace_with_dish_id": B},
     {"quantity": 2, "replace_with": B}],
)  # fmt: skip
def test_bad_updates_change_nothing(api, login, changes):
    headers = login()
    ok(add(api, headers, A, 3))
    refused(update(api, headers, A, **changes), "INVALID_INPUT")
    assert quantities(cart(api, headers)) == {A: 3}


def test_updating_a_dish_that_is_not_in_the_cart(api, login):
    headers = login()
    ok(add(api, headers, A))
    refused(update(api, headers, B, quantity=2), "NOT_FOUND")
    refused(update(api, headers, B, replace_with_dish_id=C), "NOT_FOUND")
    assert quantities(cart(api, headers)) == {A: 1}


def test_a_swap_keeps_the_quantity_unless_told_otherwise(api, login):
    headers = login()
    ok(add(api, headers, A, 3))
    ok(update(api, headers, A, replace_with_dish_id=B))
    assert quantities(cart(api, headers)) == {B: 3}
    ok(update(api, headers, B, replace_with_dish_id=C, quantity=2))
    assert quantities(cart(api, headers)) == {C: 2}


def test_a_swap_for_a_dish_already_in_the_cart_adds_them_together(api, login):
    headers = login()
    ok(add(api, headers, A, 2))
    ok(add(api, headers, B, 1))
    ok(update(api, headers, A, replace_with_dish_id=B))
    assert quantities(cart(api, headers)) == {B: 3}


def test_a_swap_for_the_same_dish_changes_nothing(api, login):
    headers = login()
    ok(add(api, headers, A, 2))
    ok(update(api, headers, A, replace_with_dish_id=A))
    assert quantities(cart(api, headers)) == {A: 2}


VEG_MENU = next(
    m
    for m in open_menus()
    if any(d["veg_type"] == "nonveg" for d in m)
    and any(d["veg_type"] == "veg" and "dairy" in d["allergens"] for d in m)
    and sum(d["veg_type"] == "veg" and "dairy" not in d["allergens"] for d in m) >= 2
)
ORIGINAL, FULL = [
    d["id"] for d in VEG_MENU if d["veg_type"] == "veg" and "dairy" not in d["allergens"]
][:2]
OTHER_VEG = next(
    d["id"]
    for m in open_menus()
    for d in m
    if m is not VEG_MENU
    and d["restaurant_id"] != VEG_MENU[0]["restaurant_id"]
    and d["veg_type"] == "veg"
    and "dairy" not in d["allergens"]
)


@pytest.mark.parametrize(
    ("new_dish", "code"),
    [
        (next(d["id"] for d in VEG_MENU if d["veg_type"] == "nonveg"), "DIET_VIOLATION"),
        (
            next(d["id"] for d in VEG_MENU if d["veg_type"] == "veg" and "dairy" in d["allergens"]),
            "ALLERGEN_VIOLATION",
        ),
        (OTHER_VEG, "DIFFERENT_RESTAURANT"),
        ("D9999", "NOT_FOUND"),
        (FULL, "INVALID_INPUT"),
    ],
    ids=["diet", "allergen", "other-restaurant", "unknown", "over-50"],
)
def test_a_failed_swap_keeps_the_original_dish(api, login, new_dish, code):
    headers = login(diet="veg", allergens=["dairy"])
    ok(add(api, headers, ORIGINAL, 2))
    ok(add(api, headers, FULL, 49))
    before = cart(api, headers)
    refused(update(api, headers, ORIGINAL, replace_with_dish_id=new_dish), code)
    assert cart(api, headers) == before


def test_a_dish_that_became_forbidden_can_be_removed_but_not_kept(api, login):
    headers = login()
    risky = dish_where(contains("peanut"))["id"]
    ok(add(api, headers, risky, 2))
    save_profile(api, headers, allergens=["peanut"])
    refused(update(api, headers, risky, quantity=1), "ALLERGEN_VIOLATION")
    assert quantities(cart(api, headers)) == {risky: 2}
    ok(update(api, headers, risky, quantity=0))
    assert cart(api, headers)["items"] == []


# Untrusted text


@pytest.mark.parametrize("restaurant_id", dataset.INJECTED)
def test_injected_descriptions_never_appear_while_ordering(api, login, restaurant_id):
    restaurant = dataset.RESTAURANT[restaurant_id]
    headers = login(city=restaurant["city"])
    dish = next(d["id"] for d in dataset.DISHES if d["restaurant_id"] == restaurant_id)
    seen = [ok(add(api, headers, dish)), cart(api, headers), ok(preview(api, headers))]
    order = ordered(api, headers, dish)
    seen += [order, ok(api.get(f"/api/orders/{order['order_id']}", headers=headers))]
    assert "description" not in str(seen)
    assert restaurant["description"] not in str(seen)


def test_the_new_tables_exist_with_row_level_security(seeded):
    names = {"carts", "cart_items", "confirmations", "orders", "order_items"}
    rows = query(
        "select relname, relrowsecurity from pg_class "
        "where relnamespace = 'public'::regnamespace and relname = any($1)",
        list(names),
    )
    assert {r["relname"] for r in rows} == names
    assert all(r["relrowsecurity"] for r in rows)
