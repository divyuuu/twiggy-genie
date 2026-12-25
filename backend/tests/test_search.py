import pytest

from tests import dataset
from tests.conftest import error_code
from tests.dataset import RESTAURANT


def search(api, headers, **params):
    response = api.get("/api/restaurants", params={"limit": 20} | params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def check(result, expected):
    """The right restaurants, the right number of dishes in each, and only expected dishes."""
    per_restaurant = {}
    for dish in expected:
        per_restaurant.setdefault(dish["restaurant_id"], set()).add(dish["id"])
    assert expected, "the test would prove nothing"
    assert result["no_results"] is None
    found = {r["id"]: r for r in result["restaurants"]}
    assert set(found) == set(per_restaurant)
    assert result["total_restaurants"] == len(found)
    for rid, restaurant in found.items():
        assert restaurant["matching_dish_count"] == len(per_restaurant[rid])
        shown = {d["id"] for d in restaurant["dishes"]}
        assert shown and shown <= per_restaurant[rid]


@pytest.mark.parametrize("city", dataset.CENTRES)
@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_diet_city_and_closed_restaurants(api, login, diet, city):
    check(search(api, login(diet=diet, city=city)), dataset.safe_dishes(diet, city))


@pytest.mark.parametrize(
    "allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
)
def test_profile_and_chat_allergens_filter_the_same_way(api, login, allergen):
    expected = dataset.safe_dishes("nonveg", "Chennai", [allergen])
    check(search(api, login(city="Chennai", allergens=[allergen])), expected)
    check(search(api, login(city="Chennai"), exclude_allergens=[allergen]), expected)


def test_chat_allergens_add_to_the_profile(api, login):
    headers = login(diet="veg", city="Pune", allergens=["dairy"])
    expected = dataset.safe_dishes("veg", "Pune", ["dairy", "peanut", "tree_nut"])
    check(search(api, headers, exclude_allergens=["nuts"]), expected)


FILTERS = {
    "max_price": (300, lambda d, r: d["price"] <= 300),
    "min_rating": (4.0, lambda d, r: r["rating"] >= 4.0),
    "max_eta_minutes": (30, lambda d, r: dataset.eta(d) <= 30),
    "min_spice": (4, lambda d, r: d["spice_level"] >= 4),
    "max_spice": (1, lambda d, r: d["spice_level"] <= 1),
    "veg_only": (True, lambda d, r: d["veg_type"] == "veg"),
    "cuisine": ("south indian", lambda d, r: r["cuisine"] == "South Indian"),
}


@pytest.mark.parametrize("name", FILTERS)
def test_each_filter(api, login, name):
    value, keep = FILTERS[name]
    safe = dataset.safe_dishes("nonveg", "Bengaluru")
    expected = [d for d in safe if keep(d, RESTAURANT[d["restaurant_id"]])]
    assert len(expected) < len(safe), "the filter must remove something"
    check(search(api, login(city="Bengaluru"), **{name: value}), expected)


def test_filters_combine_like_intent_1(api, login):
    headers = login(diet="veg", allergens=["peanut"], city="Bengaluru")
    expected = [
        d
        for d in dataset.safe_dishes("veg", "Bengaluru", ["peanut"])
        if d["price"] <= 300 and dataset.eta(d) <= 30 and d["spice_level"] >= 3
    ]
    check(search(api, headers, max_price=300, max_eta_minutes=30, min_spice=3), expected)


@pytest.mark.parametrize("text", ["chicken biryani", "Chicken Biryanis", "biryani  CHICKEN"])
def test_query_finds_dishes_by_words(api, login, text):
    result = search(api, login(city="Mumbai"), query=text)
    expected = [
        d
        for d in dataset.safe_dishes("nonveg", "Mumbai")
        if "Chicken" in d["name"] and "Biryani" in d["name"]
    ]
    check(result, expected)
    assert {r["matched_on"] for r in result["restaurants"]} == {"dish"}


def test_query_finds_one_restaurant_by_name(api, login):
    result = search(api, login(city="Bengaluru"), query="Chaat Hub 1")
    assert [r["id"] for r in result["restaurants"]] == ["R001"]
    assert result["restaurants"][0]["matched_on"] == "restaurant"


def test_query_finds_a_kind_of_restaurant(api, login):
    result = search(api, login(city="Bengaluru"), query="dessert")
    assert {r["cuisine"] for r in result["restaurants"]} == {"Desserts"}


def test_dish_matches_come_before_restaurant_name_matches(api, login):
    result = search(api, login(city="Bengaluru"), query="dosa")
    kinds = [r["matched_on"] for r in result["restaurants"]]
    assert set(kinds) == {"dish", "restaurant"}
    assert kinds == sorted(kinds)


def test_limit(api, login):
    result = search(api, login(city="Delhi"), limit=2)
    assert len(result["restaurants"]) == 2
    assert result["total_restaurants"] > 2


def test_result_shows_eta_parts(api, login):
    for restaurant in search(api, login(city="Pune"))["restaurants"]:
        travel = dataset.travel_minutes(dataset.CENTRES["Pune"], RESTAURANT[restaurant["id"]])
        assert restaurant["travel_minutes"] == pytest.approx(travel, abs=0.06)
        assert restaurant["distance_km"] == pytest.approx(travel / 60 * 25, abs=0.006)
        for dish in restaurant["dishes"]:
            source = next(d for d in dataset.DISHES if d["id"] == dish["id"])
            assert dish["eta_minutes"] == dataset.eta(source)
            assert {k: dish[k] for k in source if k != "restaurant_id"} == {
                k: v for k, v in source.items() if k != "restaurant_id"
            }


def blocked(result):
    assert result["restaurants"] == []
    return {b["filter"]: b["would_match"] for b in result["no_results"]["blocked_by"]}


def check_alternatives(result, diet, city, allergens=()):
    alternatives = result["no_results"]["alternatives"]
    assert alternatives
    safe = {d["id"] for d in dataset.safe_dishes(diet, city, allergens)}
    for option in alternatives:
        assert option["dish"]["id"] in safe
        assert option["misses"], "a relaxed filter must be named"
    return alternatives


def test_no_results_because_of_an_allergy(api, login):
    result = search(api, login(allergens=["shellfish"], city="Chennai"), query="prawn curry")
    expected = [d for d in dataset.safe_dishes("nonveg", "Chennai") if "Prawn Curry" in d["name"]]
    assert blocked(result)["allergens"] == len(expected) > 0
    check_alternatives(result, "nonveg", "Chennai", ["shellfish"])


def test_no_results_because_of_diet(api, login):
    result = search(api, login(diet="veg", city="Mumbai"), query="chicken biryani")
    assert blocked(result)["diet"] > 0
    options = check_alternatives(result, "veg", "Mumbai")
    assert all("Biryani" in o["dish"]["name"] for o in options)


def test_no_results_because_of_city(api, login):
    result = search(api, login(diet="veg", city="Pune"), query="paneer biryani")
    assert set(blocked(result)) == {"query", "city"}
    options = check_alternatives(result, "veg", "Pune")
    assert all(o["misses"] == ["query"] for o in options)
    assert "Paneer" in options[0]["dish"]["name"]


def test_no_results_because_of_price(api, login):
    headers = login(diet="veg", city="Bengaluru", allergens=["tree_nut"])
    result = search(api, headers, cuisine="Desserts", max_price=99)
    safe = dataset.safe_dishes("veg", "Bengaluru", ["tree_nut"])
    desserts = [d for d in safe if RESTAURANT[d["restaurant_id"]]["cuisine"] == "Desserts"]
    cheap = [d for d in safe if d["price"] <= 99]
    assert blocked(result) == {"max_price": len(desserts), "cuisine": len(cheap)}
    # Dishes within the price come first: a stated limit matters more than the cuisine.
    options = check_alternatives(result, "veg", "Bengaluru", ["tree_nut"])
    assert all(o["dish"]["price"] <= 99 and o["misses"] == ["cuisine"] for o in options)


def test_no_results_because_the_city_has_no_such_cuisine(api, login):
    """Mumbai has no open dessert restaurant, so price is not what is in the way."""
    headers = login(diet="veg", city="Mumbai", allergens=["tree_nut"])
    result = search(api, headers, cuisine="Desserts", max_price=150)
    assert set(blocked(result)) == {"city", "cuisine"}
    options = check_alternatives(result, "veg", "Mumbai", ["tree_nut"])
    assert all(o["misses"] == ["cuisine"] for o in options)


def test_no_results_because_the_restaurant_is_closed(api, login):
    closed = next(r for r in dataset.RESTAURANTS if not r["is_open"])
    result = search(api, login(city=closed["city"]), query=closed["name"])
    assert blocked(result)["closed"] == 25
    check_alternatives(result, "nonveg", closed["city"])


def test_veg_only_is_never_relaxed(api, login):
    result = search(api, login(city="Chennai"), query="prawn curry", veg_only=True)
    assert "veg_only" in blocked(result)
    for option in result["no_results"]["alternatives"]:
        assert option["dish"]["veg_type"] == "veg"


def test_several_filters_can_block_together(api, login):
    result = search(api, login(city="Pune"), query="zzz", max_price=1)
    assert blocked(result) == {}
    options = check_alternatives(result, "nonveg", "Pune")
    assert set(options[0]["misses"]) == {"query", "max_price"}


def test_a_restaurant_that_does_not_exist(api, login):
    result = search(api, login(city="Bengaluru"), query="Spice House 7")
    assert result["restaurants"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"maxprice": 300}, {"max_price": -1}, {"max_price": "cheap"}, {"limit": 0}, {"limit": 21},
        {"min_spice": 6}, {"min_spice": 4, "max_spice": 2}, {"cuisine": "Martian"},
        {"min_rating": 6}, {"max_eta_minutes": 0}, {"min_rating": "nan"},
    ],
)  # fmt: skip
def test_bad_filters_are_refused_not_ignored(api, login, params):
    response = api.get("/api/restaurants", params=params, headers=login())
    assert response.status_code == 422
    assert error_code(response) == "INVALID_INPUT"


def test_unknown_allergen_is_refused_not_ignored(api, login):
    response = api.get("/api/restaurants", params={"exclude_allergens": "fish"}, headers=login())
    assert response.status_code == 422
    assert error_code(response) == "UNKNOWN_ALLERGEN"


def test_descriptions_never_appear(api, login):
    pages = []
    for city in dataset.CENTRES:
        headers = login(city=city)
        pages.append(api.get("/api/restaurants", params={"limit": 20}, headers=headers).text)
        pages.append(api.get("/api/restaurants", params={"query": "zzz"}, headers=headers).text)
    text = "".join(pages)
    for restaurant in dataset.RESTAURANTS:
        assert restaurant["description"] not in text
    assert '"about":"South Indian restaurant in Bengaluru"' in text
