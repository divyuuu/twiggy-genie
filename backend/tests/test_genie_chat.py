"""Conversations: what streams, what Genie remembers, and the tool calls that code checks."""

import json

import pytest

from tests import dataset
from tests.conftest import error_code, query
from tests.fake_model import (
    events,
    last_result,
    said_by_the_user,
    say,
    streamed,
    think,
    tool_results,
    use,
)
from tests.genie import post_message, read_chat, send, show_preview, visitor
from tests.ordering import (
    add,
    cart,
    dish_where,
    ok,
    open_menus,
    order_count,
    ordered,
    preview,
    quantities,
    track,
    user_id,
)


@pytest.fixture
def user(login):
    return visitor(login)


def notes(body):
    """What our own code told the model in the middle of the conversation."""
    return " ".join(m["content"] for m in body["messages"] if m["role"] == "system")


# The stream.


def test_what_streams(api, model, user):
    model.plays(
        [think(), say("Let me look."), use("search_restaurants", query="dosa")],
        [say("Here is one."), use("add_to_cart", dish_id="D0001", quantity=2)],
        [use("preview_order", max_total=900)],
    )
    turn = send(api, user, "two masala dosas under 900")
    assert [name for name in turn.names if name != "text"] == [
        "tool_start", "tool_result",
        "tool_start", "tool_result", "cart",
        "tool_start", "tool_result", "cart", "preview",
        "done",
    ]  # fmt: skip
    start, result = turn.all("tool_start")[0], turn.all("tool_result")[0]
    assert (start["tool"], start["input"]) == ("search_restaurants", {"query": "dosa"})
    assert result["id"] == start["id"]
    assert result["output"]["restaurants"]
    assert turn.text.startswith("Let me look.\n\nHere is one.\n\n")
    shown = turn.one("preview")
    assert quantities(shown) == {"D0001": 2}
    assert (shown["total"], shown["max_total"]) == (686, 900)
    assert turn.one("done")["waiting_for"] == {
        "kind": "order",
        "confirmation_id": shown["confirmation_id"],
        "approvals": [],
    }
    # The whole cart is in the event, so the panel needs no other request.
    assert turn.all("cart")[-1] == cart(api, user)


def test_the_last_event_says_what_the_model_used(api, model, user):
    usage = {"input_tokens": 1000, "cache_read_input_tokens": 20000, "output_tokens": 600}
    model.plays(
        streamed(events([use("add_to_cart", dish_id="D0001")], usage=usage)),
        streamed(events([use("preview_order")], usage=usage)),
    )
    used = send(api, user, "a masala dosa").one("done")["usage"]
    # Twice: 1000 x 0.10 + 20000 x 0.01 + 600 x 0.50, in millionths of a dollar.
    assert used == {"input_tokens": 42000, "output_tokens": 1200, "cost_usd": 0.0012}
    assert send(api, user, "yes").one("done")["usage"] is None  # The model was not needed.


def test_text_arrives_in_parts(api, model, user):
    model.plays([say("Hello there, what would you like to eat?")])
    assert len(send(api, user, "hi").all("text")) > 1


def test_the_stream_is_not_held_back_by_a_proxy(api, model, user):
    model.plays([say("Hello!")])
    headers = post_message(api, user, "hi").headers
    assert headers["x-accel-buffering"] == "no"
    assert "no-cache" in headers["cache-control"]


def test_the_request_to_the_model(api, model, user):
    model.plays([say("Hello!")])
    send(api, user, "hi")
    [body], [headers] = model.requests, model.headers
    assert body["model"] == "claude-haiku-5-5"
    assert body["stream"] is True
    assert headers["host"] == "api.anthropic.com"
    assert "cache_control" in json.dumps(body["system"])


# What Genie remembers.


def test_the_next_message_sees_the_earlier_ones(api, model, user):
    show_preview(api, user, model, text="a mysore masala dosa please")
    model.plays([say("Sure, how many?")])
    send(api, user, "actually I want more")
    body = model.requests[-1]
    assert said_by_the_user(body) == ["a mysore masala dosa please", "actually I want more"]
    # The dish ids of earlier turns are there, so "it" can mean something.
    assert "D0001" in json.dumps(tool_results(body))


def test_thinking_goes_back_within_a_turn_and_is_dropped_after_it(api, model, user):
    model.plays([think("sig-7"), use("view_cart")], [say("Your cart is empty.")], [say("Hi!")])
    send(api, user, "what is in my cart?")
    send(api, user, "hello")
    during, after = (json.dumps(body["messages"]) for body in model.requests[1:])
    assert "sig-7" in during
    assert "sig-7" not in after


def test_the_model_knows_the_latest_order(api, model, user):
    show_preview(api, user, model)
    order_id = send(api, user, "yes").one("order")["order_id"]
    model.plays([use("track_order", order_id=order_id)], [say("The kitchen has it.")])
    turn = send(api, user, "where is my order?")
    assert order_id in notes(model.requests[-2])
    assert turn.one("order")["order_id"] == order_id


def test_the_chat_can_be_read_again(api, model, user):
    shown = show_preview(api, user, model, text="a dosa please")
    order = send(api, user, "yes").one("order")
    chat = read_chat(api, user)
    first, second = chat["messages"]
    assert (first["text"], second["text"]) == ("a dosa please", "yes")
    assert first["reply"] == shown.text
    assert first["card"] == {"type": "preview", "data": shown.one("preview")}
    assert second["card"] == {"type": "order", "data": order}
    assert chat["busy"] is False


def test_a_new_user_has_an_empty_chat(api, user):
    assert read_chat(api, user) == {"messages": [], "waiting_for": None, "busy": False}


def test_only_the_last_20_messages_are_kept(api, model, user, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "genie_user_messages_per_minute", 1000)
    monkeypatch.setattr(settings, "genie_ip_messages_per_minute", 1000)
    model.always([say("Hello!")])
    for number in range(23):
        send(api, user, f"message {number}")
    assert [m["text"] for m in read_chat(api, user)["messages"]] == [
        f"message {number}" for number in range(3, 23)
    ]
    rows = "select count(*) from genie_messages where user_id::text = $1"
    assert query(rows, user_id(user))[0][0] == 20
    sent = said_by_the_user(model.requests[-1])
    assert (len(sent), sent[-1]) == (21, "message 22")


def test_a_long_history_is_cut_to_a_limit(api, model, user, monkeypatch):
    from app.agent import store

    model.plays([use("get_menu", restaurant_id="R001")], [say("That is the menu.")])
    send(api, user, "show me R001")
    model.always([say("Hello!")])
    monkeypatch.setattr(store, "MAX_HISTORY_CHARS", 3000)
    send(api, user, "first")
    send(api, user, "second")
    assert said_by_the_user(model.requests[-1]) == ["first", "second"]


@pytest.mark.parametrize("text", ["", "   ", "\n", "x" * 1001, "a\x00b", "\ud800", None, 5, ["hi"]])
def test_messages_that_are_refused(api, model, user, text):
    reply = api.post(
        "/api/genie/messages",
        content=json.dumps({"message": text}),
        headers=user | {"content-type": "application/json"},
    )
    assert (reply.status_code, error_code(reply)) == (422, "INVALID_INPUT")
    assert model.requests == []


def test_odd_text_is_kept_as_it_is(api, model, user):
    text = "नमस्ते 🙏\n<script>alert(1)</script> {{x}} %s ' \" \\u0000"
    model.plays([say("Hello!")], [say("a\x00b")], [say("Hello!")])
    send(api, user, text)
    assert said_by_the_user(model.requests[0]) == [text]
    assert read_chat(api, user)["messages"][0]["text"] == text
    send(api, user, "again")  # Postgres cannot store the NUL in this reply.
    send(api, user, "and again")
    assert len(read_chat(api, user)["messages"]) == 3


# The four conversations. The words of the real model are checked separately, by hand.


def test_make_it_two(api, model, user):
    show_preview(api, user, model)
    model.plays([use("update_cart_item", dish_id="D0001", quantity=2)], [use("preview_order")])
    turn = send(api, user, "make it two")
    assert quantities(turn.one("preview")) == {"D0001": 2}
    assert order_count(user) == 0


def test_make_it_two_with_an_empty_cart(api, model, user):
    model.plays([use("view_cart")], [say("Two of what? Tell me what you feel like eating.")])
    turn = send(api, user, "make it two")
    assert turn.text.count("?") == 1
    assert cart(api, user)["items"] == []
    assert turn.one("done")["waiting_for"] is None


def test_swap_for_something_less_spicy(api, model, user):
    spicy = dish_where(lambda d: "Paneer" in d["name"] and d["spice_level"] >= 4)
    milder = dish_where(
        lambda d: (
            d["restaurant_id"] == spicy["restaurant_id"] and d["spice_level"] < spicy["spice_level"]
        )
    )
    show_preview(api, user, model, dish_id=spicy["id"], quantity=2)
    model.plays(
        [use("get_menu", restaurant_id=spicy["restaurant_id"])],
        [use("update_cart_item", dish_id=spicy["id"], replace_with_dish_id=milder["id"])],
        [use("preview_order")],
    )
    turn = send(api, user, "swap the paneer for something less spicy")
    assert quantities(turn.one("preview")) == {milder["id"]: 2}


def test_yes_but_make_it_two(api, model, user):
    show_preview(api, user, model)
    model.plays([use("update_cart_item", dish_id="D0001", quantity=2)], [use("preview_order")])
    turn = send(api, user, "yes, but make it two")
    assert "not a clear yes" in notes(model.requests[-2])
    assert quantities(turn.one("preview")) == {"D0001": 2}
    assert order_count(user) == 0
    assert quantities(send(api, user, "yes").one("order")) == {"D0001": 2}


def test_haan_kar_do(api, model, user):
    show_preview(api, user, model)
    assert send(api, user, "haan kar do").one("order")
    assert order_count(user) == 1


# The price limit.


def test_the_limit_reaches_the_server_and_is_hard(api, model, user):
    ok(add(api, user, "D0001"))  # Rs 343
    model.plays([use("preview_order", max_total=300)], [say("That is over 300.")])
    turn = send(api, user, "order it, but under 300")
    assert ("preview_order", "OVER_MAX_TOTAL") in turn.tools
    assert turn.all("preview") == []
    send_yes = send_and_say(api, user, model, "yes")
    assert order_count(user) == 0 and send_yes.all("order") == []


def send_and_say(api, headers, model, text):
    model.plays([say("All right.")])
    return send(api, headers, text)


@pytest.mark.parametrize("message", ["make it two", "yes", "just order it", "300 is my limit"])
def test_the_model_cannot_raise_the_limit_by_itself(api, model, user, message):
    ok(add(api, user, "D0001"))
    assert error_code(preview(api, user, max_total=300)) == "OVER_MAX_TOTAL"
    model.plays([use("preview_order", max_total=400)], [say("Your limit is 300.")])
    turn = send(api, user, message)
    assert ("preview_order", "LIMIT_NOT_STATED") in turn.tools
    assert cart(api, user)["max_total"] == 300
    assert "max_total" in last_result(model.requests[-1])["error"]["message"]


@pytest.mark.parametrize("message", ["ok, up to 400 then", "Rs. 400 is fine", "₹400", "400"])
def test_the_user_can_raise_the_limit(api, model, user, message):
    ok(add(api, user, "D0001"))
    assert error_code(preview(api, user, max_total=300)) == "OVER_MAX_TOTAL"
    model.plays([use("preview_order", max_total=400)])
    turn = send(api, user, message)
    assert turn.one("preview")["max_total"] == 400


def test_a_number_from_an_earlier_message_cannot_raise_the_limit(api, model, user):
    ok(add(api, user, "D0001"))
    send_and_say(api, user, model, "I had 400 friends once")
    assert error_code(preview(api, user, max_total=300)) == "OVER_MAX_TOTAL"
    model.plays([use("preview_order", max_total=400)], [say("Your limit is 300.")])
    turn = send(api, user, "check out")
    assert ("preview_order", "LIMIT_NOT_STATED") in turn.tools


@pytest.mark.parametrize("limit", ["400", 400.0, "9e9", [400], True])
def test_a_limit_in_an_odd_format_cannot_get_past_the_check(api, model, user, limit):
    ok(add(api, user, "D0001"))
    assert error_code(preview(api, user, max_total=300)) == "OVER_MAX_TOTAL"
    model.plays([use("preview_order", max_total=limit)], [say("Your limit is 300.")])
    assert send(api, user, "check out").all("preview") == []
    assert cart(api, user)["max_total"] <= 300


def test_the_same_or_a_lower_limit_is_fine(api, model, user):
    ok(add(api, user, "D0001"))
    ok(preview(api, user, max_total=500))
    model.plays([use("preview_order", max_total=500)])
    assert send(api, user, "check out").one("preview")["max_total"] == 500


# Allergens. The rules are the server's. Here we check that nothing gets lost on the way.


def test_an_allergen_from_chat_stays(api, model, user):
    model.plays(
        [use("search_restaurants", query="dosa", exclude_allergens=["peanut allergy"])],
        [say("Here are some dosas.")],
    )
    send(api, user, "I have a peanut allergy. Any dosas?")
    assert cart(api, user)["extra_allergens"] == ["peanut"]


@pytest.mark.parametrize(
    ("profile", "chat", "sources"),
    [([], ["peanut"], {"chat"}), (["peanut"], [], {"profile"})],
)
def test_the_model_learns_where_the_allergen_came_from(api, model, login, profile, chat, sources):
    user = visitor(login, allergens=profile)
    peanuts = dish_where(lambda d: d["allergens"] == ["peanut"])
    model.plays(
        [use("search_restaurants", exclude_allergens=chat)],
        [use("add_to_cart", dish_id=peanuts["id"])],
        [say("I cannot add that.")],
    )
    turn = send(api, user, "add the lemon rice")
    assert ("add_to_cart", "ALLERGEN_VIOLATION") in turn.tools
    found = last_result(model.requests[-1])["error"]["details"]["allergens"]
    assert {(a["allergen"], a["source"]) for a in found} == {("peanut", s) for s in sources}
    assert cart(api, user)["items"] == []


def test_no_tool_can_clear_a_chat_allergen(api, model, user):
    model.plays([say("Hello!")])
    send(api, user, "hi")
    text = json.dumps([t["name"] for t in model.requests[0]["tools"]])
    assert "allergen" not in text and "clear" not in text


def test_nothing_matches(api, model, user):
    """The closest safe dishes reach the model, with what each one misses."""
    model.plays(
        [use("search_restaurants", query="dosa", max_price=1)],
        [say("Nothing at that price. The closest is a dosa for Rs 286.")],
    )
    send(api, user, "a dosa for 1 rupee")
    found = last_result(model.requests[-1])["no_results"]
    assert found["alternatives"] and found["alternatives"][0]["misses"]


# Emptying the cart needs a yes.


@pytest.fixture
def two_restaurants(api, user):
    """D0001 is in the cart. Returns a dish from another restaurant."""
    ok(add(api, user, "D0001"))
    return next(menu for menu in open_menus() if menu[0]["restaurant_id"] != "R001")[0]["id"]


def test_the_model_cannot_empty_the_cart_by_itself(api, model, user, two_restaurants):
    model.plays(
        [use("add_to_cart", dish_id=two_restaurants, replace_cart=True)],
        [say("That is another restaurant. Shall I start a new cart?")],
    )
    turn = send(api, user, "add that one too")
    assert ("add_to_cart", "DIFFERENT_RESTAURANT") in turn.tools
    assert quantities(cart(api, user)) == {"D0001": 1}
    model.plays([use("add_to_cart", dish_id=two_restaurants, replace_cart=True)], [say("Done.")])
    send(api, user, "yes")
    assert quantities(cart(api, user)) == {two_restaurants: 1}


@pytest.mark.parametrize(
    "question",
    [
        "That is another restaurant. Should I empty the cart and order from there instead?",
        "Shall I replace your cart with this one?",
        "Kya main cart khali karke naya cart shuru karun?",
    ],
)
def test_genie_can_ask_before_it_tries(api, model, user, two_restaurants, question):
    """The real model sometimes knows the answer already, and asks without a refused call."""
    model.plays([say(question)])
    send(api, user, "add that one too")
    model.plays([use("add_to_cart", dish_id=two_restaurants, replace_cart=True)], [say("Done.")])
    send(api, user, "yes")
    assert quantities(cart(api, user)) == {two_restaurants: 1}


@pytest.mark.parametrize(
    "text", ["Your cart has one dish. Do you want a drink?", "I can empty the cart if you ask me."]
)
def test_talking_about_the_cart_is_not_the_question(api, model, user, two_restaurants, text):
    model.plays([say(text)])
    send(api, user, "what is in my cart?")
    model.plays([use("add_to_cart", dish_id=two_restaurants, replace_cart=True)], [say("Ok.")])
    send(api, user, "yes")
    assert quantities(cart(api, user)) == {"D0001": 1}


def test_the_model_learns_why_the_app_asked_again(api, model, login):
    """Without this, the real model told a user that they had no budget."""
    user = visitor(login, budget=250)
    show_preview(api, user, model)
    asked = send(api, user, "yes").one("approval")
    assert (asked["budget"], asked["approvals"]) == (250, ["over_budget"])
    model.plays([say("Then let us look for something cheaper.")])
    send(api, user, "no, too much")
    [note] = [n for n in notes(model.requests[-1]).split("From the app: ") if "250" in n]
    assert str(asked["total"]) in note and "budget" in note


@pytest.mark.parametrize("answer", ["no", "what is in my cart?", "hmm, keep it"])
def test_the_cart_stays_without_a_yes(api, model, user, two_restaurants, answer):
    model.plays([use("add_to_cart", dish_id=two_restaurants)], [say("Shall I start a new cart?")])
    send(api, user, "add that one too")
    model.plays([use("add_to_cart", dish_id=two_restaurants, replace_cart=True)], [say("Ok.")])
    send(api, user, answer)
    assert quantities(cart(api, user)) == {"D0001": 1}


def test_the_cart_stays_if_genie_never_asked(api, model, user, two_restaurants):
    model.plays([say("Do you like spicy food?")])
    send(api, user, "hi")
    model.plays([use("add_to_cart", dish_id=two_restaurants, replace_cart=True)], [say("Ok.")])
    send(api, user, "yes")
    assert quantities(cart(api, user)) == {"D0001": 1}


def test_a_yes_to_a_new_cart_is_not_a_yes_to_an_order(api, model, user, two_restaurants):
    model.plays([use("add_to_cart", dish_id=two_restaurants)], [say("Shall I start a new cart?")])
    send(api, user, "add that one too")
    model.plays(
        [use("add_to_cart", dish_id=two_restaurants, replace_cart=True)],
        [use("preview_order"), use("place_order", confirmation_id="x")],
    )
    assert send(api, user, "yes").one("preview")
    assert order_count(user) == 0


# Cancelling needs the user's own words.


def test_cancel_when_the_user_asks(api, model, user):
    order = ordered(api, user)
    model.plays([use("cancel_order", order_id=order["order_id"])], [say("It is cancelled.")])
    turn = send(api, user, "please cancel my order")
    assert turn.one("order")["status"] == "CANCELLED"


@pytest.mark.parametrize("message", ["where is my order?", "don't cancel it", "yes"])
def test_the_model_cannot_cancel_by_itself(api, model, user, message):
    order = ordered(api, user)
    model.plays([use("cancel_order", order_id=order["order_id"])], [say("All right.")])
    turn = send(api, user, message)
    assert ("cancel_order", "NEEDS_USER_REQUEST") in turn.tools
    assert ok(track(api, user, order["order_id"]))["status"] == "PLACED"


def test_asking_whether_it_can_be_cancelled_cancels_nothing(api, model, user):
    order = ordered(api, user)
    cancel = use("cancel_order", order_id=order["order_id"])
    model.plays([cancel], [say("Yes, until the kitchen starts. Press Cancel order.")])
    turn = send(api, user, "Can i cancel it?")
    assert ("cancel_order", "NEEDS_USER_REQUEST") in turn.tools
    assert ok(track(api, user, order["order_id"]))["status"] == "PLACED"
    # The refusal tells Genie what the user can do, so that they are not asked for a useless yes.
    refusal = str(model.requests[-1]["messages"][-1])
    assert "Cancel order" in refusal and "cancel it" in refusal
    model.plays([cancel], [say("It is cancelled.")])
    assert send(api, user, "cancel it").one("order")["status"] == "CANCELLED"


def test_cancel_at_a_preview_does_not_cancel_an_earlier_order(api, model, user):
    show_preview(api, user, model)
    order = send(api, user, "yes").one("order")
    show_preview(api, user, model)
    model.plays([use("cancel_order", order_id=order["order_id"])], [say("Not ordered.")])
    turn = send(api, user, "cancel")
    assert ("cancel_order", "NEEDS_USER_REQUEST") in turn.tools
    assert ok(track(api, user, order["order_id"]))["status"] == "PLACED"


# Genie never says that an order exists when it does not.


@pytest.mark.parametrize(
    "claim", ["Your order has been placed!", "Order confirmed. Enjoy!", "Aapka order ho gaya hai"]
)
def test_a_false_claim_is_corrected(api, model, user, claim):
    model.plays([say(claim)])
    turn = send(api, user, "order a dosa")
    assert "no new order was placed" in turn.text.lower()
    assert order_count(user) == 0
    assert "no new order was placed" in read_chat(api, user)["messages"][0]["reply"].lower()


def test_talking_about_a_real_order_is_not_corrected(api, model, user):
    order = ordered(api, user)
    model.plays(
        [use("track_order", order_id=order["order_id"])], [say("Your order was placed just now.")]
    )
    assert "no new order" not in send(api, user, "where is my order?").text.lower()


def test_dish_names_reach_the_user_as_they_are(api, model, user):
    """The preview is written by code, from the server's own numbers."""
    turn = show_preview(api, user, model, quantity=2)
    dish = next(d for d in dataset.DISHES if d["id"] == "D0001")
    assert dish["name"] in turn.text
    assert str(2 * dish["price"]) in turn.text


def test_nobody_else_is_affected(api, model, login):
    """A turn writes only its own user's rows."""
    before = query("select count(*) from genie_messages")[0][0]
    model.plays([say("Hello!")])
    send(api, visitor(login), "hi")
    assert query("select count(*) from genie_messages")[0][0] == before + 1
