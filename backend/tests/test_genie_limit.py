"""A price limit that the user wrote counts, also when the model forgets to pass it on."""

import pytest

from app.agent.approval import stated_limit
from tests.dataset import DISHES
from tests.fake_model import say, use
from tests.genie import Turn, send, show_preview, visitor
from tests.ordering import add, cart, ok, order_count, preview

DISH = {d["id"]: d for d in DISHES}
DOSA = "D0001"  # Rs 343.


@pytest.fixture
def user(login):
    return visitor(login)


@pytest.mark.parametrize(
    ("message", "limit"),
    [
        ("a dessert under 150", 150),
        ("order something spicy under 300 that arrives in 30 minutes, no peanuts", 300),
        ("something that arrives within 30 minutes, under Rs. 300", 300),
        ("dinner below ₹1,500 please", 1500),
        ("lunch for up to 1.5k", 1500),
        ("less than 250 rupees", 250),
        ("not more than Rs 400", 400),
        ("max 500", 500),
        ("300 ke andar kuch spicy", 300),
        ("200 rs se kam", 200),
        ("२०० से कम", 200),
        ("under 200, no wait, under 350", 350),
    ],
)
def test_words_that_state_a_limit(message, limit):
    assert stated_limit(message) == limit


@pytest.mark.parametrize(
    "message",
    [
        "I want noodles",
        "make it 200",
        "something above 300",
        "more than 300 is fine",
        "within 120 minutes",
        "under 30",  # Could be minutes.
        "two dosas under 150 each",
        "three plates, under Rs 200 per plate",
        "under 500 calories",
        "max 100 people",
        "Chaat Hub 100",
        "my order from 200 days ago",
    ],
)
def test_words_that_do_not(message):
    assert stated_limit(message) is None


def test_a_limit_that_the_model_forgets(api, model, user):
    calls = [use("add_to_cart", dish_id=DOSA)], [use("preview_order")]
    model.plays(*calls, [say("That is over your limit.")])
    turn = send(api, user, "a masala dosa under 300")
    assert ("preview_order", "OVER_MAX_TOTAL") in turn.tools
    assert turn.all("preview") == []
    assert cart(api, user)["max_total"] == 300


def test_a_limit_from_an_earlier_message(api, model, user):
    """The answer "yes" to a dish above the limit does not end the limit."""
    model.plays([say("Nothing fits. The closest is a dosa for Rs 343. Would you like that?")])
    send(api, user, "a dosa under 150")
    calls = [use("add_to_cart", dish_id=DOSA)], [use("preview_order")]
    model.plays(*calls, [say("That is over your limit.")])
    turn = send(api, user, "Yes please, the first one you mentioned.")
    assert ("preview_order", "OVER_MAX_TOTAL") in turn.tools
    assert turn.all("preview") == [] and order_count(user) == 0


def test_the_model_cannot_send_a_higher_limit_than_the_user_wrote(api, model, user):
    calls = [use("add_to_cart", dish_id=DOSA)], [use("preview_order", max_total=400)]
    model.plays(*calls, [say("Your limit is 300.")])
    turn = send(api, user, "a masala dosa under 300")
    assert ("preview_order", "LIMIT_NOT_STATED") in turn.tools
    assert turn.all("preview") == []


def test_the_user_can_give_a_new_limit(api, model, user):
    model.plays([say("Nothing fits.")])
    send(api, user, "a dosa under 150")
    model.plays([use("add_to_cart", dish_id=DOSA)], [use("preview_order", max_total=350)])
    assert send(api, user, "350 is fine then").one("preview")["max_total"] == 350


def test_a_new_limit_replaces_the_one_that_the_server_remembers(api, model, user):
    ok(add(api, user, DOSA))
    ok(preview(api, user, max_total=500))
    model.plays([use("preview_order")], [say("That is over your limit.")])
    turn = send(api, user, "show it again, but it must stay under 300")
    assert ("preview_order", "OVER_MAX_TOTAL") in turn.tools
    assert cart(api, user)["max_total"] == 300


def test_an_older_message_does_not_replace_the_limit_of_the_server(api, model, user):
    model.plays([say("Nothing fits.")])
    send(api, user, "a dosa under 150")
    ok(add(api, user, DOSA))
    ok(preview(api, user, max_total=500))
    model.plays([use("preview_order")])
    assert send(api, user, "check out").one("preview")["max_total"] == 500


def test_the_options_remember_it(api, model, user):
    model.plays([use("search_restaurants", query="dosa", let_user_choose=True)])
    choice = send(api, user, "a dosa under 300").one("options")
    assert choice["max_total"] == 300
    assert all(option["price"] <= 300 for option in choice["options"])
    picked = {"choice_id": choice["choice_id"], "dish_id": choice["options"][0]["dish_id"]}
    turn = Turn(api.post("/api/genie/choose", json=picked, headers=user))
    assert turn.one("preview")["max_total"] == 300


def test_a_limit_for_one_more_dish_is_left_to_the_model(api, model, user):
    """ "Add a snack under 200" is about the snack, not about the whole order."""
    ok(add(api, user, DOSA))
    cheap = next(
        d["id"]
        for d in DISHES
        if d["restaurant_id"] == DISH[DOSA]["restaurant_id"] and d["name"] != DISH[DOSA]["name"]
    )
    model.plays([use("add_to_cart", dish_id=cheap)], [use("preview_order")])
    turn = send(api, user, "add a snack too, under 200")
    assert turn.one("preview")["max_total"] is None


def test_an_order_ends_it(api, model, user):
    show_preview(api, user, model, text="a masala dosa under 400")
    assert cart(api, user)["max_total"] == 400
    assert send(api, user, "yes").one("order")
    show_preview(api, user, model, quantity=2, text="two more of those")
    assert cart(api, user)["max_total"] is None
