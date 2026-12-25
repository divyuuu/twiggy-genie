import pytest

from tests.conftest import query
from tests.ordering import (
    add,
    basket,
    fill_cart,
    ok,
    order_count,
    place,
    preview,
    refused,
    update,
    user_id,
)

BOTH = {"approve_over_budget": True, "approve_high_value": True}


def usable_ids(headers):
    return query(
        "select id from confirmations "
        "where user_id::text = $1 and used_at is null and expires_at > now()",
        user_id(headers),
    )


# Above 2000


@pytest.mark.parametrize("total", [1999, 2000])
def test_up_to_2000_needs_no_second_approval(api, login, total):
    headers = login()
    fill_cart(api, headers, total)
    shown = ok(preview(api, headers))
    assert shown["approvals_required"] == []
    assert ok(place(api, headers, shown["confirmation_id"]))["total"] == total


def test_2001_needs_a_second_approval(api, login):
    headers = login()
    fill_cart(api, headers, 2001)
    shown = ok(preview(api, headers))
    assert shown["approvals_required"] == ["high_value"]
    error = refused(place(api, headers, shown["confirmation_id"]), "APPROVAL_REQUIRED")
    assert error["details"]["approvals_required"] == ["high_value"]
    assert error["details"]["total"] == 2001
    assert order_count(headers) == 0
    order = ok(place(api, headers, shown["confirmation_id"], approve_high_value=True))
    assert order["total"] == 2001
    assert order_count(headers) == 1


def test_a_quantity_can_push_the_total_above_2000(api, login):
    headers = login()
    [(first, quantity), *_] = basket(2000).items()
    fill_cart(api, headers, 2000)
    assert ok(preview(api, headers))["approvals_required"] == []
    ok(update(api, headers, first, quantity=quantity + 1))
    shown = ok(preview(api, headers))
    assert shown["total"] > 2000
    assert shown["approvals_required"] == ["high_value"]
    refused(place(api, headers, shown["confirmation_id"]), "APPROVAL_REQUIRED")
    assert order_count(headers) == 0


@pytest.mark.parametrize(
    ("budget", "total"), [(None, 2001), (100, 500), (100, 2001)], ids=["value", "budget", "both"]
)
def test_flags_on_the_first_call_are_still_challenged(api, login, budget, total):
    headers = login(budget=budget)
    fill_cart(api, headers, total)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, confirmation_id, **BOTH), "APPROVAL_REQUIRED")
    assert order_count(headers) == 0
    ok(place(api, headers, confirmation_id, **BOTH))


def test_a_new_preview_is_challenged_again(api, login):
    headers = login()
    fill_cart(api, headers, 2001)
    first = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, first), "APPROVAL_REQUIRED")
    second = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, second, **BOTH), "APPROVAL_REQUIRED")
    assert order_count(headers) == 0


def test_asking_again_without_the_flag_never_places_the_order(api, login):
    headers = login()
    fill_cart(api, headers, 2001)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    for flags in ({}, {}, {"approve_high_value": False}, {"approve_over_budget": True}):
        refused(place(api, headers, confirmation_id, **flags), "APPROVAL_REQUIRED")
    assert order_count(headers) == 0


def test_a_misspelt_flag_is_an_error(api, login):
    headers = login()
    fill_cart(api, headers, 2001)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    refused(place(api, headers, confirmation_id, approve_all=True), "INVALID_INPUT")


# The limit the user stated


def test_over_max_total_gives_no_confirmation_id(api, login):
    headers = login()
    fill_cart(api, headers, 500)
    response = preview(api, headers, max_total=499)
    refused(response, "OVER_MAX_TOTAL")
    assert "confirmation_id" not in response.text
    assert usable_ids(headers) == []


def test_exactly_max_total_is_allowed(api, login):
    headers = login()
    fill_cart(api, headers, 500)
    ok(place(api, headers, ok(preview(api, headers, max_total=500))["confirmation_id"]))


def test_an_id_from_before_the_limit_was_stated_cannot_be_used(api, login):
    headers = login()
    fill_cart(api, headers, 500)
    old_id = ok(preview(api, headers))["confirmation_id"]
    refused(preview(api, headers, max_total=300), "OVER_MAX_TOTAL")
    refused(place(api, headers, old_id, **BOTH), "CONFIRMATION_EXPIRED")
    assert order_count(headers) == 0


@pytest.mark.parametrize("body", [{"max_total": -1}, {"max_total": "cheap"}, {"maxtotal": 300}])
def test_a_bad_limit_is_an_error_and_not_ignored(api, login, body):
    headers = login()
    fill_cart(api, headers, 500)
    refused(preview(api, headers, **body), "INVALID_INPUT")
    assert usable_ids(headers) == []


# The profile budget


def test_over_budget_asks_again(api, login):
    headers = login(budget=499)
    fill_cart(api, headers, 500)
    shown = ok(preview(api, headers))
    assert shown["approvals_required"] == ["over_budget"]
    error = refused(place(api, headers, shown["confirmation_id"]), "APPROVAL_REQUIRED")
    assert error["details"]["approvals_required"] == ["over_budget"]
    assert error["details"]["budget"] == 499
    refused(
        place(api, headers, shown["confirmation_id"], approve_high_value=True),
        "APPROVAL_REQUIRED",
    )
    assert order_count(headers) == 0
    ok(place(api, headers, shown["confirmation_id"], approve_over_budget=True))


def test_exactly_the_budget_needs_no_approval(api, login):
    headers = login(budget=500)
    fill_cart(api, headers, 500)
    ok(place(api, headers, ok(preview(api, headers))["confirmation_id"]))


def test_no_budget_means_no_budget_check(api, login):
    headers = login()
    fill_cart(api, headers, 1999)
    shown = ok(preview(api, headers))
    assert shown["approvals_required"] == []
    ok(place(api, headers, shown["confirmation_id"]))


def test_a_budget_of_zero_is_a_budget(api, login):
    headers = login(budget=0)
    ok(add(api, headers, "D0001"))
    assert ok(preview(api, headers))["approvals_required"] == ["over_budget"]


def test_both_approvals_are_asked_for_once_and_both_are_needed(api, login):
    headers = login(budget=1000)
    fill_cart(api, headers, 2001)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    error = refused(place(api, headers, confirmation_id), "APPROVAL_REQUIRED")
    assert error["details"]["approvals_required"] == ["over_budget", "high_value"]
    for flag in BOTH:
        refused(place(api, headers, confirmation_id, **{flag: True}), "APPROVAL_REQUIRED")
    assert order_count(headers) == 0
    ok(place(api, headers, confirmation_id, **BOTH))
    assert order_count(headers) == 1
