from types import SimpleNamespace

import pytest

from app.guardrails.rules import blocked_reasons, diet_allows
from tests import dataset


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_diet_rule_matches_the_dataset_for_all_3000_dishes(diet):
    for dish in dataset.DISHES:
        allowed = diet_allows(diet, dish["veg_type"], dish["jain_friendly"])
        assert allowed == dataset.diet_ok(diet, dish), dish["id"]


def test_unknown_diet_or_veg_type_allows_nothing():
    assert not diet_allows("vegan", "veg", True)
    assert not diet_allows("veg", "mystery", True)
    assert not diet_allows("nonveg", "mystery", True)


def reasons(**changes):
    values = {
        "veg_type": "veg", "jain_friendly": True, "dish_allergens": [], "is_open": True,
        "restaurant_city": "Pune", "diet": "veg", "allergens": [], "city": "Pune",
    } | changes  # fmt: skip
    return blocked_reasons(
        dish=SimpleNamespace(
            veg_type=values["veg_type"],
            jain_friendly=values["jain_friendly"],
            allergens=values["dish_allergens"],
        ),
        restaurant=SimpleNamespace(is_open=values["is_open"], city=values["restaurant_city"]),
        diet=values["diet"],
        allergens=values["allergens"],
        city=values["city"],
    )


def test_a_safe_dish_has_no_blocked_reasons():
    assert reasons() == []


@pytest.mark.parametrize(
    "allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
)
def test_each_allergen_blocks(allergen):
    assert reasons(dish_allergens=[allergen], allergens=[allergen]) == ["ALLERGEN_VIOLATION"]
    assert reasons(dish_allergens=[allergen], allergens=[]) == []


def test_every_reason_is_reported_together():
    assert reasons(
        veg_type="nonveg", dish_allergens=["egg"], allergens=["egg"], is_open=False, city="Delhi"
    ) == ["DIET_VIOLATION", "ALLERGEN_VIOLATION", "RESTAURANT_CLOSED", "OUT_OF_CITY"]
