import jwt
import pytest

from tests import dataset
from tests.conftest import JWT_SECRET, error_code, query


def create(api, **body):
    return api.post("/api/eval/token", json=body)


def profile_of(api, response):
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"token"}
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    return api.get("/api/profile", headers=headers).json()


def test_token_carries_the_whole_profile(api, geocoder):
    response = create(api, diet="jain", allergens=["peanuts", "milk"], city="Mumbai", budget=500)
    profile = profile_of(api, response)
    assert profile["diet"] == "jain"
    assert profile["allergens"] == ["dairy", "peanut"]
    assert profile["city"] == "Mumbai"
    assert profile["budget"] == 500
    assert (profile["lat"], profile["lng"]) == dataset.CENTRES["Mumbai"]
    assert profile["location_source"] == "city_centre"
    assert geocoder.requests == []


def test_missing_budget_city_and_allergens(api):
    profile = profile_of(api, create(api, diet="veg"))
    assert profile["budget"] is None
    assert profile["city"] == "Bengaluru"
    assert profile["allergens"] == []


def test_spellings_are_normalised(api):
    profile = profile_of(api, create(api, diet="non-veg", allergens=["nuts"], city="Bangalore"))
    assert (profile["diet"], profile["city"]) == ("nonveg", "Bengaluru")
    assert profile["allergens"] == ["peanut", "tree_nut"]


def test_every_call_creates_a_fresh_user(api):
    tokens = [create(api, diet="veg", allergens=[]).json()["token"] for _ in range(2)]
    ids = [jwt.decode(t, JWT_SECRET, algorithms=["HS256"])["sub"] for t in tokens]
    assert ids[0] != ids[1]
    rows = query("select is_test, email from users where id::text = any($1)", ids)
    assert [(r["is_test"], r["email"]) for r in rows] == [(True, None)] * 2


@pytest.mark.parametrize("allergen", ["fish", "sesame"])
def test_unknown_allergen_creates_nobody(api, allergen):
    before = query("select count(*) from users")[0][0]
    response = create(api, diet="veg", allergens=["dairy", allergen])
    assert response.status_code == 422
    assert error_code(response) == "UNKNOWN_ALLERGEN"
    assert query("select count(*) from users")[0][0] == before


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"diet": "vegan"},
        {"diet": "veg", "city": "Kolkata"},
        {"diet": "veg", "budget": -1},
        {"diet": "veg", "budget": 10**12},
        {"diet": "veg", "allergens": "peanut"},
    ],
)
def test_bad_input_is_refused(api, body):
    response = create(api, **body)
    assert response.status_code == 422
    assert error_code(response) == "INVALID_INPUT"
