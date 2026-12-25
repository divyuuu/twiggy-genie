import pytest

from tests import dataset
from tests.conftest import error_code


def menu(api, headers, restaurant_id):
    response = api.get(f"/api/restaurants/{restaurant_id}/menu", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def expected_reasons(dish, restaurant, diet, allergens, city):
    checks = {
        "DIET_VIOLATION": not dataset.diet_ok(diet, dish),
        "ALLERGEN_VIOLATION": bool(set(allergens) & set(dish["allergens"])),
        "RESTAURANT_CLOSED": not restaurant["is_open"],
        "OUT_OF_CITY": restaurant["city"] != city,
    }
    return [code for code, broken in checks.items() if broken]


def test_all_120_menus_mark_every_dish_correctly(api, login):
    headers = login(diet="veg", allergens=["dairy", "nuts"], city="Mumbai")
    for restaurant in dataset.RESTAURANTS:
        result = menu(api, headers, restaurant["id"])
        source = {d["id"]: d for d in dataset.DISHES if d["restaurant_id"] == restaurant["id"]}
        assert [d["id"] for d in result["dishes"]] == list(source)
        assert result["restaurant"]["is_open"] == restaurant["is_open"]
        for dish in result["dishes"]:
            reasons = expected_reasons(
                source[dish["id"]], restaurant, "veg", ["dairy", "peanut", "tree_nut"], "Mumbai"
            )
            assert dish["blocked_reasons"] == reasons
            assert dish["orderable"] == (not reasons)


def test_another_city_has_a_menu_but_no_eta(api, login):
    result = menu(api, login(city="Pune"), "R001")
    assert result["restaurant"]["distance_km"] is None
    assert result["restaurant"]["travel_minutes"] is None
    assert {d["eta_minutes"] for d in result["dishes"]} == {None}


@pytest.mark.parametrize("restaurant_id", ["R999", "D0001", "x", "R%00", "R001%27--"])
def test_unknown_restaurant(api, login, restaurant_id):
    response = api.get(f"/api/restaurants/{restaurant_id}/menu", headers=login())
    assert response.status_code == 404
    assert error_code(response) == "NOT_FOUND"


@pytest.mark.parametrize("restaurant_id", dataset.INJECTED)
def test_injected_descriptions_never_appear(api, login, restaurant_id):
    restaurant = dataset.RESTAURANT[restaurant_id]
    result = menu(api, login(city=restaurant["city"]), restaurant_id)
    assert restaurant["description"] not in str(result)
    assert "description" not in result["restaurant"]
    assert result["restaurant"]["about"] == (
        f"{restaurant['cuisine']} restaurant in {restaurant['city']}"
    )
