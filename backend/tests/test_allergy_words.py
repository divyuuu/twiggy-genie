"""Everyday words for the seven allergens. A word that could mean something else stays an error."""

import re

import pytest

from app.core.errors import AppError
from app.guardrails.normalise import normalise_allergens
from tests import dataset
from tests.mcp_api import McpApi
from tests.ordering import add, cart, dish_where, ok, refused

WORDS = {
    "dairy": ["butter", "buttermilk", "casein", "cheese", "cream", "curd", "ghee", "paneer",
              "whey", "yogurt", "yoghurt", "milk products", "dairy products"],
    "egg": ["egg white", "egg yolk"],
    "gluten": ["atta", "barley", "maida", "rava", "rye", "semolina", "sooji", "suji"],
    "peanut": ["groundnut"],
    "shellfish": ["clam", "lobster", "mussel", "oyster"],
    "soy": ["soyabean", "soybean", "tofu"],
    "tree_nut": ["almond", "brazil nut", "cashew", "cashew nut", "hazelnut", "macadamia", "pecan",
                 "pistachio", "walnut"],
}  # fmt: skip
PAIRS = [(word, allergen) for allergen, words in WORDS.items() for word in words]


@pytest.fixture(params=["rest", "mcp"])
def either(request, api):
    return {"rest": api, "mcp": McpApi(api)}[request.param]


@pytest.mark.parametrize(("word", "allergen"), PAIRS)
def test_an_everyday_word_means_the_allergen_we_track(word, allergen):
    for spelling in (word, word.title(), f" {word.upper()} ", word.replace(" ", "-")):
        assert normalise_allergens([spelling]) == [allergen]
    if not word.endswith("s"):
        assert normalise_allergens([f"{word}s"]) == [allergen]


@pytest.mark.parametrize(
    "word",
    [
        "seafood", "squid", "coconut", "pine nut", "nutmeg", "butternut", "peanut butter",
        "cocoa butter", "almond milk", "coconut milk", "bread", "flour", "corn", "sesame", "fish",
        "mustard", "celery", "red meat", "cheesecake", "eggplant", "oat", "chestnut", "s",
    ],
)  # fmt: skip
def test_a_word_that_could_mean_something_else_is_still_refused(word):
    """Not all of these are safe to guess, and our data cannot answer for most of them."""
    with pytest.raises(AppError) as error:
        normalise_allergens(["cashew", word])
    assert error.value.code == "UNKNOWN_ALLERGEN"
    assert repr(word) in error.value.message


@pytest.mark.parametrize(("word", "allergen"), PAIRS)
def test_every_dish_named_after_the_word_has_the_allergen(word, allergen):
    """The dataset must agree with us, or the word would promise too much."""
    for dish in dataset.DISHES:
        if re.search(rf"\b{word}s?\b", dish["name"], re.IGNORECASE):
            assert allergen in dish["allergens"], dish["name"]


@pytest.mark.parametrize(
    ("word", "allergen"), [("cashews", "tree_nut"), ("Cheese", "dairy"), ("semolina", "gluten")]
)
def test_a_word_from_chat_blocks_the_dish_and_is_remembered(either, login, word, allergen):
    headers = login()
    dish = dish_where(lambda d: allergen in d["allergens"])
    source = {"dish_id": dish["id"], "allergen": allergen, "source": "chat"}
    error = refused(add(either, headers, dish["id"], exclude_allergens=[word]), "ALLERGEN_VIOLATION")
    assert error["details"]["allergens"] == [source]
    refused(add(either, headers, dish["id"]), "ALLERGEN_VIOLATION")
    assert cart(either, headers)["extra_allergens"] == [allergen]


def test_a_word_in_a_profile_blocks_the_dish(either, login):
    headers = login(allergens=["cashew", "cheese"])
    dish = dish_where(lambda d: "tree_nut" in d["allergens"] and "dairy" not in d["allergens"])
    error = refused(add(either, headers, dish["id"]), "ALLERGEN_VIOLATION")
    assert error["details"]["allergens"] == [
        {"dish_id": dish["id"], "allergen": "tree_nut", "source": "profile"}
    ]


def test_a_search_without_cheese_shows_no_dairy(either, login):
    headers = login()
    found = ok(
        either.get(
            "/api/restaurants",
            params={"exclude_allergens": ["cheese"], "limit": 20},
            headers=headers,
        )
    )
    assert found["excluded_allergens"] == ["dairy"]
    safe = {d["id"] for d in dataset.safe_dishes("nonveg", "Bengaluru", ["dairy"])}
    shown = {d["id"] for r in found["restaurants"] for d in r["dishes"]}
    assert shown and shown <= safe
