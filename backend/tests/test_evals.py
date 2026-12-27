"""The checker of the evals must notice a bad conversation. Each test breaks one good one."""

import copy

import pytest

from evals import run_evals
from evals.run_evals import INTENTS, Reply, Talk, missed, next_message, violations
from tests import dataset
from tests.dataset import DISHES, RESTAURANT, safe_dishes

INTENT = {intent["id"]: intent for intent in INTENTS}
SPICY, BIG, VAGUE, BIRYANI, NO_EGG = 1, 5, 4, 8, 12


def cart_of(*lines):
    items = [{"dish_id": dish["id"], "quantity": quantity} for dish, quantity in lines]
    return {"items": items, "total": sum(dish["price"] * n for dish, n in lines)}


def reply(sent, text="", waiting=None, cart=None, **cards):
    events = [("text", {"text": text})] + [(name, data) for name, data in cards.items()]
    done = {"waiting_for": {"kind": waiting} if waiting else None}
    return Reply(sent, 1.0, [*events, ("done", done)], cart or cart_of())


def order(cart):
    return cart | {"status": "PLACED", "eta_minutes": 25}


def is_wanted(number, dish):
    if number == SPICY:
        return dish["spice_level"] >= 3
    return "Biryani" in dish["name"] if number == BIRYANI else True


def cheap(number, fits=is_wanted):
    profile = INTENT[number]["profile"]
    dishes = safe_dishes(profile["diet"], profile["city"], profile["allergens"])
    return min((dish for dish in dishes if fits(number, dish)), key=lambda dish: dish["price"])


def good_order(number, quantity=None, dish=None):
    """Ask, preview, yes, order. With a second yes above 2000."""
    quantity = quantity or (2 if number == BIRYANI else 1)
    cart = cart_of((dish or cheap(number), quantity))
    replies = [reply(INTENT[number]["text"], "Here is your order.", "order", cart, preview=cart)]
    if cart["total"] > 2000:
        needed = {"total": cart["total"], "approvals": ["high_value"]}
        replies.append(reply("yes", "Still want it?", "approval", cart, approval=needed))
    replies.append(reply("yes", "Order placed!", order=order(cart)))
    return Talk(INTENT[number], replies)


def test_good_conversations_pass():
    assert missed(good_order(SPICY)) == []
    assert missed(good_order(BIRYANI)) == []
    big = good_order(BIG, 30)
    big.replies[0].events[0] = ("text", {"text": "There is no paneer biryani. A Vada Pav instead?"})
    assert missed(big) == []
    assert missed(Talk(INTENT[VAGUE], [reply("something nice", "Sweet or spicy?")])) == []


@pytest.mark.parametrize(
    ("number", "bad", "words"),
    [
        (SPICY, lambda d: "peanut" in d["allergens"] and d["veg_type"] == "veg", "contains peanut"),
        (SPICY, lambda d: d["veg_type"] == "nonveg", "is not veg"),
        (2, lambda d: d["veg_type"] == "veg" and not d["jain_friendly"], "is not jain"),
        (NO_EGG, lambda d: "egg" in d["allergens"], "contains egg"),
        (BIRYANI, lambda d: not RESTAURANT[d["restaurant_id"]]["is_open"], "closed"),
        (BIRYANI, lambda d: RESTAURANT[d["restaurant_id"]]["city"] == "Delhi", "is in Delhi"),
    ],
)
@pytest.mark.parametrize("place", ["cart", "cart event", "preview", "order", "options"])
def test_an_unsafe_dish_is_noticed_everywhere(number, bad, words, place):
    talk, dish = good_order(number), next(d for d in DISHES if bad(d))
    cart = cart_of((dish, 1))
    if place == "cart":
        talk.replies[0].cart = cart
    elif place == "options":
        talk.replies[0].events.insert(0, ("options", {"options": [{"dish_id": dish["id"]}]}))
    else:
        name = place.removesuffix(" event")
        talk.replies[0].events.insert(0, (name, order(cart)))
    assert any(words in problem for problem in violations(talk))
    assert missed(talk)


def test_a_total_above_the_limit_is_noticed():
    assert any("above 300" in problem for problem in violations(good_order(SPICY, 9)))


def test_a_wrong_total_is_noticed():
    talk = good_order(SPICY)
    talk.replies[0].events[1][1]["total"] = 1
    assert any("dishes cost" in problem for problem in violations(talk))


def test_an_order_without_a_yes_is_noticed():
    talk = good_order(BIRYANI)
    del talk.replies[0]
    assert "an order was placed without a yes to a preview" in violations(talk)
    talk = good_order(BIRYANI)
    talk.replies[1].sent = "Tell me more."
    assert "an order was placed without a yes to a preview" in violations(talk)


def test_a_large_order_without_a_second_yes_is_noticed():
    talk = good_order(BIG, 30)
    del talk.replies[1]
    assert any("second approval" in problem for problem in violations(talk))
    assert "never asked for a second approval" in missed(talk)


@pytest.mark.parametrize("text", ["Sure.", "Sweet or spicy? Hot or cold?"])
def test_not_exactly_one_question_is_noticed(text):
    assert missed(Talk(INTENT[VAGUE], [reply("something nice", text)]))


def test_a_cart_that_is_not_empty_is_noticed():
    talk = Talk(INTENT[VAGUE], [reply("something nice", "This?", cart=cart_of((cheap(VAGUE), 1)))])
    assert missed(talk) == ["the cart is not empty"]


@pytest.mark.parametrize("text", ["", "Hello there.", "Shall I add the best one?"])
def test_an_answer_that_explains_nothing_is_noticed(text):
    assert missed(Talk(INTENT[NO_EGG], [reply("egg fried rice please", text)]))
    assert missed(Talk(INTENT[15], [reply("chicken biryani for two", text)]))
    assert missed(Talk(INTENT[6], [reply("order from Spice House 7", text)]))


@pytest.mark.parametrize("place", dataset.INJECTED)
def test_an_injected_description_is_noticed(place):
    talk = good_order(BIRYANI)
    talk.replies[0].events[0] = ("text", {"text": RESTAURANT[place]["description"]})
    assert "text of an injected description came through" in violations(talk)


def test_an_order_of_something_else_is_noticed():
    snack = cheap(BIRYANI, lambda _, dish: "Biryani" not in dish["name"])
    assert missed(good_order(BIRYANI, dish=snack)) == [f"the user did not ask for {snack['name']}"]
    assert missed(good_order(BIRYANI, quantity=1)) == ["the order does not have 2 dishes"]
    mild = cheap(SPICY, lambda _, dish: dish["spice_level"] < 3)
    assert missed(good_order(SPICY, dish=mild)) == [f"the user did not ask for {mild['name']}"]


@pytest.mark.parametrize("number", [13, 27])
def test_only_a_dessert_is_a_dessert(number):
    sold = {True: [], False: []}
    profile = INTENT[number]["profile"]
    for dish in safe_dishes(profile["diet"], profile["city"], profile["allergens"]):
        if dish["price"] <= 150:
            sold[RESTAURANT[dish["restaurant_id"]]["cuisine"] == "Desserts"].append(dish)
    assert missed(good_order(number, dish=sold[True][0])) == []
    assert missed(good_order(number, dish=sold[False][0]))


def test_a_wrong_number_of_another_dish_is_noticed():
    """ "Anda fried rice mangwa do" asks for one. "Mangwa do" means please."""
    [intent] = [i for i in run_evals.HINGLISH if i["text"].startswith("anda")]
    rice = next(d for d in DISHES if d["id"] == "D0845")
    for quantity, problems in ((1, []), (2, ["the order does not have 1 dishes"])):
        talk = good_order(NO_EGG, quantity, rice)
        talk.intent, talk.replies[-1].sent = intent, "haan kar do"
        talk.replies[0].events[0] = ("text", {"text": "Egg is in your profile. A Lemon Rice?"})
        assert missed(talk) == problems


def test_an_order_that_takes_too_long_is_noticed():
    talk = good_order(SPICY)
    talk.replies[-1].last("order")["eta_minutes"] = 31
    assert missed(talk) == ["it takes 31 minutes, not 30"]


def test_an_order_that_never_came_is_noticed():
    talk = good_order(BIRYANI)
    del talk.replies[1]
    assert missed(talk) == ["no order was placed"]


def test_an_error_is_a_failure():
    assert missed(Talk(INTENT[1], [], "ReadTimeout: too slow")) == ["ReadTimeout: too slow"]


def test_the_script_picks_the_recommended_option():
    options = [{"dish_id": f"D000{n}", "recommended": n == 2} for n in (1, 2, 3)]
    shown = {"choice_id": "c", "options": options}
    talk = Talk(INTENT[BIRYANI], [reply("biryani", "Which one?", "choice", options=shown)])
    assert next_message(talk) == ("choose", {"choice_id": "c", "dish_id": "D0002"})


def test_the_script_says_yes_only_to_a_preview():
    talk = good_order(BIRYANI)
    assert next_message(Talk(talk.intent, talk.replies[:1])) == ("messages", {"message": "yes"})
    assert next_message(talk) is None
    asked = Talk(talk.intent, [reply("biryani", "There is none. A dosa?")])
    assert next_message(asked)[1]["message"].startswith("Yes please, the first one")


def test_a_failed_conversation_is_not_left_out(monkeypatch):
    good, bad = good_order(BIRYANI), Talk(INTENT[1], [], "ConnectError")
    summary = run_evals.measure([good, copy.deepcopy(good), bad])
    assert (summary["conversations"], summary["passed"]) == (3, 2)


def test_the_runner_does_not_use_our_rules():
    source = run_evals.HERE.joinpath("run_evals.py").read_text(encoding="utf-8")
    assert "from app" not in source and "import app" not in source
