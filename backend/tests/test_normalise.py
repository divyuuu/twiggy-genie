import pytest

from app.core.errors import AppError
from app.guardrails.normalise import normalise_allergens, normalise_city, normalise_diet


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("veg", "veg"), ("Veg", "veg"), ("vegetarian", "veg"),
        ("jain", "jain"), (" JAIN ", "jain"),
        ("eggetarian", "eggetarian"),
        ("nonveg", "nonveg"), ("non-veg", "nonveg"), ("Non Veg", "nonveg"),
        ("non_veg", "nonveg"), ("non-vegetarian", "nonveg"),
    ],
)  # fmt: skip
def test_diet_spellings(raw, expected):
    assert normalise_diet(raw) == expected


@pytest.mark.parametrize("raw", ["", "vegan", "keto", "none"])
def test_unknown_diet_is_rejected(raw):
    with pytest.raises(AppError) as error:
        normalise_diet(raw)
    assert error.value.code == "INVALID_INPUT"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Bengaluru", "Bengaluru"), ("bengaluru", "Bengaluru"), ("Bangalore", "Bengaluru"),
        ("Bombay", "Mumbai"), ("New Delhi", "Delhi"), ("Madras", "Chennai"),
        (" pune ", "Pune"), ("HYDERABAD", "Hyderabad"),
        (None, "Bengaluru"), ("", "Bengaluru"), ("  ", "Bengaluru"),
    ],
)  # fmt: skip
def test_city_spellings_and_default(raw, expected):
    assert normalise_city(raw) == expected


def test_unknown_city_is_rejected():
    with pytest.raises(AppError) as error:
        normalise_city("Kolkata")
    assert error.value.code == "INVALID_INPUT"
    assert "Pune" in error.value.hint


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (["peanuts"], ["peanut"]), (["groundnut"], ["peanut"]), (["Groundnuts"], ["peanut"]),
        (["milk"], ["dairy"]), (["lactose"], ["dairy"]), (["wheat"], ["gluten"]),
        (["soya"], ["soy"]), (["eggs"], ["egg"]),
        (["prawn"], ["shellfish"]), (["Prawns"], ["shellfish"]),
        (["shrimp"], ["shellfish"]), (["crab"], ["shellfish"]),
        (["nuts"], ["peanut", "tree_nut"]), (["nut"], ["peanut", "tree_nut"]),
        (["tree nuts"], ["tree_nut"]), (["tree-nut"], ["tree_nut"]), (["Tree_Nuts"], ["tree_nut"]),
        (["milk", "DAIRY", "lactose"], ["dairy"]),
        (["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"],
         ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]),
        ([], []),
    ],
)  # fmt: skip
def test_allergen_aliases(raw, expected):
    assert normalise_allergens(raw) == expected


@pytest.mark.parametrize("raw", ["fish", "sesame", "", "none", "mustard"])
def test_unknown_allergen_is_rejected_and_named(raw):
    with pytest.raises(AppError) as error:
        normalise_allergens(["peanut", raw])
    assert error.value.code == "UNKNOWN_ALLERGEN"
    assert repr(raw) in error.value.message
    assert "does not track" in error.value.message
