"""The user chooses the restaurant: real options, and no change to the cart before a reply."""

import asyncio
import json

import httpx2
import pytest

from app.agent.approval import picked_option
from tests import dataset
from tests.conftest import error_code
from tests.dataset import RESTAURANT, eta, safe_dishes
from tests.fake_model import last_result, say, tool_results, use
from tests.genie import Turn, read_chat, send, visitor
from tests.ordering import (
    add,
    cart,
    ok,
    open_menus,
    order_count,
    preview,
    quantities,
    save_profile,
    update,
)

DISH = {d["id"]: d for d in dataset.DISHES}


@pytest.fixture
def user(login):
    return visitor(login)


def ask(search="noodles", **arguments):
    """The model's call for a user who names a dish and no restaurant."""
    return use("search_restaurants", query=search, let_user_choose=True, **arguments)


def show_options(api, headers, model, text="I want noodles", **arguments):
    model.plays([ask(**arguments)])
    return send(api, headers, text)


def tap(api, headers, choice, dish_id):
    body = {"choice_id": choice["choice_id"], "dish_id": dish_id}
    return api.post("/api/genie/choose", json=body, headers=headers)


def places(options):
    return [DISH[option["dish_id"]]["restaurant_id"] for option in options]


def notes(body):
    return " ".join(m["content"] for m in body["messages"] if m["role"] == "system")


# When the options appear.


@pytest.mark.parametrize("arguments", [{"search": "noodles"}, {"search": "", "cuisine": "Chinese"},
                                       {"search": "chinese"}])  # fmt: skip
def test_several_restaurants_match_so_the_user_chooses(api, model, user, arguments):
    turn = show_options(api, user, model, **arguments)
    choice = turn.one("options")
    assert 2 <= len(choice["options"]) <= 3
    assert len(set(places(choice["options"]))) == len(choice["options"])
    assert cart(api, user)["items"] == []
    assert turn.all("preview") == []
    assert turn.text.count("?") == 1  # The one clarifying question.
    waiting = {"kind": "choice", "choice_id": choice["choice_id"]}
    assert turn.one("done")["waiting_for"] == waiting
    assert len(model.requests) == 1


def test_only_one_restaurant_matches_so_nobody_is_asked(api, model, login):
    user = visitor(login, city="Mumbai")
    assert len({d["restaurant_id"] for d in safe_dishes("nonveg", "Mumbai")
                if "Noodles" in d["name"]}) == 1  # fmt: skip
    model.plays(
        [ask()],
        lambda body: [use("add_to_cart", dish_id=first_found(body))],
        [use("preview_order")],
    )
    turn = send(api, user, "I want noodles")
    assert turn.all("options") == []
    assert "Noodles" in turn.one("preview")["items"][0]["name"]


def first_found(body):
    return last_result(body)["restaurants"][0]["dishes"][0]["id"]


@pytest.mark.parametrize("extra", [{}, {"let_user_choose": False}])
def test_genie_chooses_when_the_user_leaves_it_to_genie(api, model, user, extra):
    """ "The cheapest", "you pick", or a restaurant's name: the model does not ask for options."""
    model.plays(
        [use("search_restaurants", query="noodles", **extra)],
        lambda body: [use("add_to_cart", dish_id=first_found(body))],
        [use("preview_order")],
    )
    turn = send(api, user, "noodles, you pick")
    assert turn.all("options") == []
    assert turn.one("preview")


def test_nothing_matches_so_there_are_no_options(api, model, user):
    model.plays([ask("pizza")], [say("There is no pizza here.")])
    turn = send(api, user, "I want pizza")
    assert turn.all("options") == []
    assert last_result(model.requests[-1])["no_results"]


def test_other_food_is_not_shown_as_if_it_was_what_the_user_asked_for(api, model, user):
    """There is no pizza. Noodles instead need a sentence that says so, not just cards."""
    model.plays(
        [ask("pizza")],
        [ask("", cuisine="Chinese")],
        [say("There is no pizza here. Would you like noodles instead?")],
    )
    turn = send(api, user, "I want pizza")
    assert turn.tools == [("search_restaurants", None), ("search_restaurants", "NOTHING_FOUND")]
    assert turn.all("options") == []


@pytest.mark.parametrize("second", [{"search": "noodles"}, {"search": "", "cuisine": "Chinese"}])
def test_a_second_search_may_still_show_options(api, model, user, second):
    """After another word for the same dish, or after a cuisine that the user did not name."""
    first = ask("ramen noodles") if second["search"] else ask("", cuisine="Italian")
    model.plays([first], [ask(**second)])
    assert send(api, user, "some dinner please").one("options")


def test_a_restaurant_that_only_has_the_word_in_its_name_is_no_option(api, model, login):
    """ "Dosa Junction 51" in Delhi sells no dosa."""
    user = visitor(login, city="Delhi")
    assert not [d for d in safe_dishes("nonveg", "Delhi") if "Dosa" in d["name"]]
    model.plays([ask("dosa")], [say("There is no dosa in Delhi.")])
    turn = send(api, user, "I want a dosa")
    assert turn.all("options") == []


def test_no_options_after_something_was_added_for_the_user(api, model, user):
    model.plays([use("add_to_cart", dish_id="D0001"), ask()], [say("I added a dosa.")])
    turn = send(api, user, "a dosa, and noodles")
    assert turn.all("options") == []
    assert quantities(cart(api, user)) == {"D0001": 1}


# What is on the cards.


@pytest.mark.parametrize(
    ("profile", "search", "filters", "passes"),
    [
        ({"diet": "veg", "allergens": ["peanut"], "city": "Pune"}, "noodles", {}, None),
        ({"diet": "jain", "city": "Mumbai"}, "", {"cuisine": "Healthy"}, None),
        ({"diet": "eggetarian", "allergens": ["dairy"], "city": "Chennai"}, "biryani", {}, None),
        ({"city": "Chennai"}, "biryani", {"max_price": 280}, lambda d: d["price"] <= 280),
        ({"city": "Chennai"}, "biryani", {"max_eta_minutes": 45}, lambda d: eta(d) <= 45),
        ({"city": "Chennai"}, "biryani", {"max_total": 600, "quantity": 2},
         lambda d: d["price"] * 2 <= 600),
        ({"city": "Chennai"}, "biryani", {"exclude_allergens": ["dairy"]},
         lambda d: "dairy" not in d["allergens"]),
    ],
)  # fmt: skip
def test_every_option_is_a_real_dish_inside_every_limit(
    api, model, login, profile, search, filters, passes
):
    user = visitor(login, **profile)
    options = show_options(api, user, model, search=search, **filters).one("options")["options"]
    diet = profile.get("diet", "nonveg")
    safe = {d["id"] for d in safe_dishes(diet, profile["city"], profile.get("allergens", ()))}
    assert len(options) >= 2
    for option in options:
        dish = DISH[option["dish_id"]]
        restaurant = RESTAURANT[dish["restaurant_id"]]
        assert dish["id"] in safe
        assert passes is None or passes(dish)
        assert (option["name"], option["price"], option["rating"], option["eta_minutes"]) == (
            dish["name"], dish["price"], dish["rating"], eta(dish),
        )  # fmt: skip
        assert option["restaurant"] == {"id": restaurant["id"], "name": restaurant["name"]}


def cuisines_with_a_choice():
    """Every city and cuisine with at least two open restaurants."""
    places = [(r["city"], r["cuisine"]) for r in dataset.RESTAURANTS if r["is_open"]]
    return sorted({place for place in places if places.count(place) > 1})


@pytest.mark.parametrize(("city", "cuisine"), cuisines_with_a_choice())
def test_one_option_is_recommended_with_a_true_reason(api, model, login, city, cuisine):
    user = visitor(login, city=city)
    options = show_options(api, user, model, search="", cuisine=cuisine).one("options")["options"]
    [best] = [option for option in options if option["recommended"]]
    others = [option for option in options if option is not best]
    assert best["rating"] == max(option["rating"] for option in options)
    assert all(option["reason"] is None for option in others)
    reason = best["reason"].lower()
    claims = {
        "highest rated": all(best["rating"] > other["rating"] for other in others),
        "lowest price": all(best["price"] < other["price"] for other in others),
        "fastest": all(best["eta_minutes"] < other["eta_minutes"] for other in others),
    }
    assert {name for name in claims if name in reason} == {n for n, true in claims.items() if true}
    assert reason


@pytest.mark.parametrize(
    "extra",
    [{"options": [{"dish_id": "D0010", "price": 1}]}, {"reason": "The user loves it"},
     {"recommended": "D0010"}, {"dish_ids": ["D0010"]}, {"quantity": 0}, {"quantity": 51},
     {"quantity": "2"}, {"quantity": True}, {"max_total": -1}, {"max_total": "300"}],
)  # fmt: skip
def test_the_model_cannot_write_a_card(api, model, user, extra):
    model.plays([ask(**extra)], [say("Let me try that again.")])
    turn = send(api, user, "I want noodles")
    assert turn.tools == [("search_restaurants", "INVALID_INPUT")]
    assert turn.all("options") == []


def test_text_of_the_model_is_not_on_a_card(api, model, user):
    model.plays([say("Eat at Fake Palace for Rs 1!"), ask()])
    assert "Fake" not in json.dumps(send(api, user, "I want noodles").one("options"))


@pytest.mark.parametrize("city", dataset.CENTRES)
def test_no_restaurant_description_is_sent_with_the_options(api, model, login, city):
    shown = ""
    for place, cuisine in cuisines_with_a_choice():
        if place == city:
            turn = show_options(api, visitor(login, city=city), model, search="", cuisine=cuisine)
            assert turn.one("options")
            shown += turn.raw
    assert shown
    assert not [r["id"] for r in dataset.RESTAURANTS if r["description"][:30] in shown]


def test_the_server_gets_only_its_own_filters(api, model, user):
    turn = show_options(api, user, model, quantity=2, max_total=900)
    sent = turn.one("tool_start")["input"]
    assert sent == {"query": "noodles", "max_price": 450, "limit": 3}


def test_a_limit_that_is_remembered_also_counts(api, model, login):
    user = visitor(login, city="Chennai")
    ok(add(api, user, next(d["id"] for d in safe_dishes("nonveg", "Chennai"))))
    preview(api, user, max_total=520)
    options = show_options(api, user, model, search="biryani", quantity=2).one("options")["options"]
    assert options and all(option["price"] * 2 <= 520 for option in options)


def test_the_model_cannot_raise_a_remembered_limit_here(api, model, user):
    ok(add(api, user, "D0001"))
    preview(api, user, max_total=300)
    model.plays([ask(max_total=900)], [say("Your limit is 300.")])
    turn = send(api, user, "I want noodles")
    assert turn.tools == [("search_restaurants", "LIMIT_NOT_STATED")]


# The cart cannot change until the user replies.


def test_nothing_runs_after_the_options(api, model, user):
    dish = next(d["id"] for d in safe_dishes("nonveg", "Bengaluru") if "Noodles" in d["name"])
    grab = [use("add_to_cart", dish_id=dish), use("preview_order")]
    model.plays([ask(), *grab])
    model.always(grab)
    turn = send(api, user, "I want noodles")
    assert turn.tools == [("search_restaurants", None)]
    assert turn.names[-1] == "done" and turn.one("options")
    assert len(model.requests) == 1
    assert cart(api, user)["items"] == []
    model.plays([say("They are rated above 4.")])
    send(api, user, "are they any good?")
    codes = [r["error"]["code"] for error, r in tool_results(model.requests[-1]) if error]
    assert codes == ["NOT_RUN", "NOT_RUN"]


def test_a_filled_cart_does_not_change_either(api, model, user):
    ok(add(api, user, "D0001", 2))
    before = cart(api, user)
    model.plays([
        ask(),
        use("update_cart_item", dish_id="D0001", quantity=0),
        use("add_to_cart", dish_id="D0002", replace_cart=True),
    ])  # fmt: skip
    assert send(api, user, "I want noodles").one("options")
    assert cart(api, user) == before


# The user replies: a tap.


def test_a_tap_adds_that_dish_and_shows_the_preview(api, model, user):
    choice = show_options(api, user, model, text="noodles for two", quantity=2).one("options")
    picked = choice["options"][1]["dish_id"]
    turn = Turn(tap(api, user, choice, picked))
    assert turn.tools == [("add_to_cart", None), ("preview_order", None)]
    assert quantities(turn.one("preview")) == {picked: 2}
    assert turn.one("done")["waiting_for"]["kind"] == "order"
    assert len(model.requests) == 1  # No second question, because the model is not asked.
    assert order_count(user) == 0
    assert read_chat(api, user)["messages"][-1]["text"] == "The second one"
    assert quantities(send(api, user, "yes").one("order")) == {picked: 2}


def test_the_limit_is_kept_until_the_preview(api, model, user):
    choice = show_options(api, user, model, quantity=2, max_total=900).one("options")
    turn = Turn(tap(api, user, choice, choice["options"][0]["dish_id"]))
    assert turn.one("preview")["max_total"] == 900


def test_a_tap_still_works_after_a_reload(api, model, user):
    choice = show_options(api, user, model).one("options")
    chat = read_chat(api, user)
    assert chat["messages"][-1]["card"] == {"type": "options", "data": choice}
    assert chat["waiting_for"] == {"kind": "choice", "choice_id": choice["choice_id"]}
    assert Turn(tap(api, user, choice, choice["options"][0]["dish_id"])).one("preview")
    assert read_chat(api, user)["waiting_for"]["kind"] == "order"


def closed(response):
    assert (response.status_code, error_code(response)) == (409, "CHOICE_CLOSED")


def test_only_the_open_options_can_be_tapped(api, model, user, login):
    first = show_options(api, user, model).one("options")
    dish = first["options"][0]["dish_id"]
    second = show_options(api, user, model, text="and again").one("options")
    closed(tap(api, user, first, dish))  # Older options.
    closed(tap(api, user, second, "D0001"))  # A dish that was not offered.
    closed(tap(api, user, {"choice_id": "made up"}, dish))
    closed(tap(api, visitor(login), second, dish))  # Another user.
    assert cart(api, user)["items"] == []
    Turn(tap(api, user, second, dish))  # The real one still works, once.
    closed(tap(api, user, second, dish))
    assert quantities(cart(api, user)) == {dish: 1}


@pytest.mark.parametrize("extra", [{"quantity": 5}, {"max_total": 9}, {"approve": ["high_value"]}])
def test_a_tap_can_say_nothing_else(api, model, user, extra):
    choice = show_options(api, user, model).one("options")
    body = {"choice_id": choice["choice_id"], "dish_id": choice["options"][0]["dish_id"]} | extra
    reply = api.post("/api/genie/choose", json=body, headers=user)
    assert (reply.status_code, error_code(reply)) == (422, "INVALID_INPUT")


def test_five_taps_at_the_same_time_add_it_once(base_url, api, model, user):
    choice = show_options(api, user, model).one("options")
    dish = choice["options"][0]["dish_id"]
    body = {"choice_id": choice["choice_id"], "dish_id": dish}

    async def run():
        async with httpx2.AsyncClient(base_url=base_url, headers=user, timeout=30) as client:
            taps = [client.post("/api/genie/choose", json=body) for _ in range(5)]
            return await asyncio.gather(*taps)

    assert sorted(r.status_code for r in asyncio.run(run())) == [200, 409, 409, 409, 409]
    assert quantities(cart(api, user)) == {dish: 1}


def test_an_options_id_is_not_a_yes_to_an_order(api, model, user):
    ok(add(api, user, "D0001"))
    choice = show_options(api, user, model).one("options")
    body = {"confirmation_id": choice["choice_id"]}
    refused = api.post("/api/genie/confirm", json=body, headers=user)
    assert error_code(refused) == "CONFIRMATION_INVALID"
    assert order_count(user) == 0


# The user replies: words.


@pytest.mark.parametrize(
    ("message", "position"),
    [("the first one", 0), ("The second one", 1), ("third", 2), ("Second one please!", 1),
     ("1", 0), ("option 2", 1), ("number 3", 2), ("2nd", 1), ("the last one", -1),
     ("I'll take the first one", 0), ("add the first one please", 0), ("ok, the second one", 1),
     ("pehla wala", 0), ("doosra", 1), ("teesra wala", 2), ("दूसरा वाला", 1),
     ("the recommended one", "best"), ("you pick", "best"), ("any", "best"), ("yes", "best"),
     ("haan", "best"), ("koi bhi", "best")],
)  # fmt: skip
def test_words_that_pick_an_option(message, position):
    expected = {"best": 1, -1: 2}.get(position, position)
    assert picked_option(message, count=3, recommended=1) == expected


@pytest.mark.parametrize(
    "message",
    ["", "one", "the", "please", "4", "two", "two of the first", "the first one but two of them",
     "first or second", "first and second", "not the first one", "the first one?", "no",
     "is the second one spicy?", "none of them", "something else", "cancel", "yes but cheaper",
     "make it two", "the cheapest", "first 2", "don't add the first one", "second last"],
)  # fmt: skip
def test_words_that_do_not_simply_pick_an_option(message):
    assert picked_option(message, count=3, recommended=1) is None


def test_there_is_no_third_of_two():
    assert picked_option("the third one", count=2, recommended=0) is None
    assert picked_option("the last one", count=2, recommended=0) == 1


def test_the_first_one_adds_it_and_shows_the_preview(api, model, user):
    choice = show_options(api, user, model, text="noodles for two", quantity=2).one("options")
    turn = send(api, user, "the first one")
    assert quantities(turn.one("preview")) == {choice["options"][0]["dish_id"]: 2}
    assert len(model.requests) == 1
    assert order_count(user) == 0


def test_yes_takes_the_recommended_one_and_orders_nothing(api, model, user):
    options = show_options(api, user, model).one("options")["options"]
    [best] = [option["dish_id"] for option in options if option["recommended"]]
    turn = send(api, user, "yes")
    assert quantities(turn.one("preview")) == {best: 1}
    assert order_count(user) == 0


def test_any_other_answer_goes_to_the_model_with_what_it_needs(api, model, user):
    choice = show_options(api, user, model, quantity=2, max_total=900).one("options")
    dish = choice["options"][1]["dish_id"]
    model.plays([use("add_to_cart", dish_id=dish, quantity=2)], [use("preview_order")])
    turn = send(api, user, "the one from the second restaurant, thanks")
    note = notes(model.requests[-2])
    assert all(option["dish_id"] in note for option in choice["options"])
    assert "quantity 2" in note
    # Names come from the data, so they are never part of what the app says.
    assert not any(option["restaurant"]["name"] in note for option in choice["options"])
    # The limit is kept even if the model forgets it.
    assert turn.one("preview")["max_total"] == 900


def test_the_model_cannot_raise_the_limit_after_the_options(api, model, user):
    choice = show_options(api, user, model, max_total=500).one("options")
    dish = choice["options"][0]["dish_id"]
    model.plays(
        [use("add_to_cart", dish_id=dish)],
        [use("preview_order", max_total=800)],
        [say("Your limit is 500.")],
    )
    turn = send(api, user, "that first place sounds good")
    assert ("preview_order", "LIMIT_NOT_STATED") in turn.tools


def test_the_options_close_after_another_message(api, model, user):
    choice = show_options(api, user, model).one("options")
    model.plays([say("Noodles are wheat, so they have gluten.")])
    turn = send(api, user, "do noodles have gluten?")
    assert turn.one("done")["waiting_for"] is None
    closed(tap(api, user, choice, choice["options"][0]["dish_id"]))


# Something changed, or the cart is not empty.


def test_choosing_starts_a_new_cart_only_after_a_warning(api, model, user):
    ok(add(api, user, "D0001"))
    shown = show_options(api, user, model)
    choice = shown.one("options")
    assert choice["cart_restaurant"] == {"id": "R001", "name": RESTAURANT["R001"]["name"]}
    assert "new cart" in shown.text
    dish = choice["options"][0]["dish_id"]
    turn = Turn(tap(api, user, choice, dish))
    assert quantities(turn.one("preview")) == {dish: 1}


def test_a_cart_that_was_empty_is_never_replaced_without_asking(api, model, user):
    choice = show_options(api, user, model).one("options")
    assert choice["cart_restaurant"] is None
    ok(add(api, user, "D0001"))  # On another device.
    dish = choice["options"][0]["dish_id"]
    turn = Turn(tap(api, user, choice, dish))
    assert turn.all("preview") == []
    assert quantities(cart(api, user)) == {"D0001": 1}
    assert "new" in turn.text and "?" in turn.text
    model.plays([use("add_to_cart", dish_id=dish, replace_cart=True)], [use("preview_order")])
    assert quantities(send(api, user, "yes").one("preview")) == {dish: 1}
    assert dish in notes(model.requests[-1])


def test_an_option_in_the_same_restaurant_keeps_the_cart(api, model, user):
    menu = next(m for m in open_menus() if any("Noodles" in d["name"] for d in m))
    other = next(d["id"] for d in menu if "Noodles" not in d["name"])
    ok(add(api, user, other))
    choice = show_options(api, user, model).one("options")
    dish = next(o["dish_id"] for o in choice["options"]
                if o["restaurant"]["id"] == menu[0]["restaurant_id"])  # fmt: skip
    turn = Turn(tap(api, user, choice, dish))
    assert quantities(turn.one("preview")) == {other: 1, dish: 1}


def test_the_rules_are_checked_again_after_the_tap(api, model, user):
    choice = show_options(api, user, model).one("options")
    save_profile(api, user, allergens=["gluten"])  # Noodles have gluten.
    turn = Turn(tap(api, user, choice, choice["options"][0]["dish_id"]))
    assert turn.tools == [("add_to_cart", "ALLERGEN_VIOLATION")]
    assert "gluten" in turn.text
    assert cart(api, user)["items"] == []


def test_a_cart_above_the_limit_gets_no_preview(api, model, user):
    menu = next(m for m in open_menus() if any("Noodles" in d["name"] for d in m))
    other = next(d["id"] for d in menu if "Noodles" not in d["name"])
    ok(add(api, user, other, 3))
    choice = show_options(api, user, model, max_total=500).one("options")
    dish = next(o["dish_id"] for o in choice["options"]
                if o["restaurant"]["id"] == menu[0]["restaurant_id"])  # fmt: skip
    turn = Turn(tap(api, user, choice, dish))
    assert turn.tools[-1] == ("preview_order", "OVER_MAX_TOTAL")
    assert turn.all("preview") == []
    ok(update(api, user, other, quantity=0))


def test_options_that_never_reached_the_browser_are_not_open(api, model, user, monkeypatch):
    from app.agent.stream import EventStream

    async def lost(self):
        return False

    monkeypatch.setattr(EventStream, "all_delivered", lost)
    show_options(api, user, model)
    monkeypatch.undo()
    assert read_chat(api, user)["waiting_for"] is None
    model.plays([say("Which noodles do you mean?")])
    assert send(api, user, "the first one").all("preview") == []


def test_other_mcp_clients_do_not_see_the_extra_inputs(api, model, user):
    model.plays([say("Hello!")])
    send(api, user, "hi")
    [search] = [t for t in model.requests[0]["tools"] if t["name"] == "search_restaurants"]
    own = {"let_user_choose", "quantity", "max_total"}
    assert own <= set(search["input_schema"]["properties"])
    from app.mcp.tools import TOOLS

    [real] = [t for t in TOOLS if t.name == "search_restaurants"]
    assert not own & set(real.input.model_json_schema()["properties"])
