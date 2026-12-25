import uuid

import httpx2
import pytest

from tests import dataset
from tests.conftest import error_code

INDIRANAGAR = (12.9810684, 77.6443636)
HOME = {
    "diet": "veg",
    "allergens": ["peanut"],
    "budget": 600,
    "city": "Bengaluru",
    "area": "Indiranagar",
    "pincode": "560038",
    "address": "Flat 9, Secret Towers",
}


def found(lat, lng):
    return lambda request: httpx2.Response(200, json=[{"lat": str(lat), "lon": str(lng)}])


@pytest.fixture
def user(api):
    body = {"email": f"{uuid.uuid4().hex}@example.com", "password": "long enough password"}
    return {"Authorization": f"Bearer {api.post('/api/auth/signup', json=body).json()['token']}"}


def save(api, user, **changes):
    body = {k: v for k, v in (HOME | changes).items() if v is not None}
    return api.put("/api/profile", json=body, headers=user)


def location(response):
    assert response.status_code == 200, response.text
    body = response.json()
    return (body["lat"], body["lng"]), body["location_source"]


def test_typed_address_is_geocoded(api, user, geocoder):
    geocoder.reply = found(*INDIRANAGAR)
    saved = save(api, user)
    assert location(saved) == (INDIRANAGAR, "geocoded")
    assert api.get("/api/profile", headers=user).json() == saved.json()
    assert {k: saved.json()[k] for k in HOME} == HOME


def test_geocoding_identifies_the_app_and_sends_no_personal_data(api, user, geocoder):
    save(api, user)
    [request] = geocoder.requests
    assert "github.com/divyuuu/twiggy-genie" in request.headers["user-agent"]
    assert request.url.params["q"] == "Indiranagar, Bengaluru, 560038"
    assert "Secret" not in str(request.url)
    assert "example.com" not in str(request.url) + str(request.headers)


def test_the_address_never_reaches_the_logs(api, user, geocoder, caplog):
    with caplog.at_level("INFO"):
        save(api, user)
        geocoder.reply = fail_to_connect
        save(api, user, area="Koramangala")
    assert len(geocoder.requests) == 2
    assert "geocoding failed: ConnectError" in caplog.text
    assert "Indiranagar" not in caplog.text
    assert "Koramangala" not in caplog.text


def test_the_eta_uses_the_saved_location(api, user, geocoder):
    geocoder.reply = found(*INDIRANAGAR)
    save(api, user)
    menu = api.get("/api/restaurants/R001/menu", headers=user).json()
    assert menu["eta_is_approximate"] is False
    expected = {d["id"]: dataset.eta(d, INDIRANAGAR) for d in dataset.DISHES[:25]}
    assert {d["id"]: d["eta_minutes"] for d in menu["dishes"]} == expected


def fail_to_connect(request):
    raise httpx2.ConnectError("down")


@pytest.mark.parametrize(
    "reply",
    [
        lambda request: httpx2.Response(200, json=[]),
        lambda request: httpx2.Response(503, text="busy"),
        lambda request: httpx2.Response(200, text="not json"),
        lambda request: httpx2.Response(200, json=[{"lat": "x"}]),
        lambda request: httpx2.Response(200, json=[{"lat": "nan", "lon": "nan"}]),
        fail_to_connect,
        found(19.0760, 72.8777),
    ],
    ids=["no-match", "http-error", "not-json", "bad-shape", "nan", "network", "wrong-city"],
)
def test_falls_back_to_the_city_centre(api, user, geocoder, reply):
    geocoder.reply = reply
    assert location(save(api, user)) == (dataset.CENTRES["Bengaluru"], "city_centre")
    menu = api.get("/api/restaurants/R001/menu", headers=user).json()
    assert menu["eta_is_approximate"] is True


def test_thirty_km_is_the_limit(api, user, geocoder):
    lat, lng = dataset.CENTRES["Bengaluru"]
    geocoder.reply = found(lat + 29.5 / 111.19, lng)
    assert location(save(api, user, area="Near"))[1] == "geocoded"
    geocoder.reply = found(lat + 30.5 / 111.19, lng)
    assert location(save(api, user, area="Far"))[1] == "city_centre"


def test_geocodes_only_when_the_address_changes(api, user, geocoder):
    geocoder.reply = found(*INDIRANAGAR)
    save(api, user)
    assert location(save(api, user, budget=900)) == (INDIRANAGAR, "geocoded")
    assert len(geocoder.requests) == 1
    save(api, user, area="Koramangala", pincode="560034")
    assert len(geocoder.requests) == 2


def test_browser_location_skips_geocoding_and_survives_other_edits(api, user, geocoder):
    here = (12.93, 77.61)
    assert location(save(api, user, lat=here[0], lng=here[1])) == (here, "browser")
    assert location(save(api, user, budget=700)) == (here, "browser")
    assert geocoder.requests == []


def test_browser_location_in_another_city_is_not_used(api, user):
    saved = save(api, user, lat=19.0760, lng=72.8777)
    assert location(saved) == (dataset.CENTRES["Bengaluru"], "city_centre")


def test_moving_city_drops_the_old_location(api, user):
    save(api, user, lat=12.93, lng=77.61)
    moved = save(api, user, city="Pune", area="Kothrud", pincode="411038")
    assert location(moved) == (dataset.CENTRES["Pune"], "city_centre")


@pytest.mark.parametrize(
    "changes",
    [
        {"area": None}, {"area": "  "}, {"pincode": None}, {"pincode": "56003"},
        {"pincode": "5600381"}, {"pincode": "56003a"}, {"pincode": "060038"},
        {"lat": 12.9}, {"lat": 91, "lng": 77}, {"diet": None}, {"diet": "vegan"},
        {"allergens": None}, {"city": None}, {"budget": -5}, {"address": "a\u0000b"},
    ],
)  # fmt: skip
def test_bad_profiles_are_refused(api, user, changes):
    response = save(api, user, **changes)
    assert response.status_code == 422
    assert error_code(response) == "INVALID_INPUT"
    assert api.get("/api/profile", headers=user).status_code == 409


def test_unknown_allergen_is_refused(api, user):
    assert error_code(save(api, user, allergens=["sesame"])) == "UNKNOWN_ALLERGEN"


def test_test_users_never_trigger_geocoding(api, login, geocoder):
    headers = login(diet="veg", city="Bengaluru")
    assert location(save(api, headers))[1] == "city_centre"
    assert geocoder.requests == []


def test_users_only_see_their_own_profile(api, login):
    first, second = login(diet="veg", city="Pune"), login(diet="jain", city="Delhi")
    assert api.get("/api/profile", headers=first).json()["city"] == "Pune"
    assert api.get("/api/profile", headers=second).json()["city"] == "Delhi"
