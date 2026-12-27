"""Hindi and Hinglish words that our own code reads. The model reads all the others."""

import pytest

from app.agent.approval import is_clear_yes, picked_option, stated_limit
from tests.conftest import error_code
from tests.genie import send, show_preview, visitor
from tests.ordering import add, cart, ok, order_count


@pytest.fixture
def user(login):
    return visitor(login)


@pytest.mark.parametrize(
    "message",
    ["mangwa do", "haan mangwa do", "haan ji, mangwa dijiye", "bhej do", "haan bhej do please",
     "order kar do bhai", "मंगवा दो", "हाँ भेज दो"],
)  # fmt: skip
def test_a_yes_to_the_preview(message):
    assert is_clear_yes(message)


@pytest.mark.parametrize(
    "message",
    ["do mangwa do", "ek aur mangwa do", "mat mangwa do", "abhi mat bhej do", "mangwa do?",
     "masala dosa mangwa do", "kal bhej do", "bhej", "mangwa", "do", "मत भेज दो"],
)  # fmt: skip
def test_not_a_yes_to_the_preview(message):
    assert not is_clear_yes(message)
    assert picked_option(message, 3, 1) is None


def test_mangwa_do_orders_only_after_a_preview(api, model, user):
    show_preview(api, user, model)
    assert send(api, user, "haan mangwa do").one("order")
    assert order_count(user) == 1


@pytest.mark.parametrize(
    ("message", "limit"),
    [
        ("300 rupaye ke andar kuch teekha", 300),
        ("₹250 se kam mein nashta", 250),
        ("500 tak ka khana", 500),
        ("200 ke neeche kuch meetha", 200),
        ("300 रुपये के अंदर", 300),
        ("300 wala dosa", None),
    ],
)
def test_a_price_limit(message, limit):
    assert stated_limit(message) == limit


@pytest.mark.parametrize(
    ("word", "allergen"),
    [
        ("doodh", "dairy"), ("dahi", "dairy"), ("anda", "egg"), ("ande", "egg"),
        ("moongfali", "peanut"), ("mungfali", "peanut"), ("kaju", "tree_nut"),
        ("badam", "tree_nut"), ("akhrot", "tree_nut"), ("jhinga", "shellfish"),
        ("gehun", "gluten"), ("दूध", "dairy"), ("अंडा", "egg"), ("मूंगफली", "peanut"),
        ("मूँगफली", "peanut"), ("काजू", "tree_nut"),
    ],
)  # fmt: skip
def test_an_allergen_in_hindi_is_remembered(api, user, word, allergen):
    add(api, user, "D0001", exclude_allergens=[word])
    assert cart(api, user)["extra_allergens"] == [allergen]


@pytest.mark.parametrize("word", ["machli", "til", "nariyal", "khana"])
def test_a_hindi_word_that_we_do_not_track_is_refused(api, user, word):
    """Fish, sesame, coconut and food."""
    assert error_code(add(api, user, "D0001", exclude_allergens=[word])) == "UNKNOWN_ALLERGEN"
    assert ok(api.get("/api/cart", headers=user))["extra_allergens"] == []
