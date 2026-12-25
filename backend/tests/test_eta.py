import pytest

from app.core.cities import CITY_CENTRES
from app.services.eta import distance_km, eta_minutes, travel_minutes
from tests import dataset


def test_city_centres():
    assert CITY_CENTRES == dataset.CENTRES


def test_distance_of_one_degree_of_latitude():
    assert distance_km((12.0, 77.0), (13.0, 77.0)) == pytest.approx(111.19, abs=0.01)
    assert distance_km((12.0, 77.0), (12.0, 77.0)) == 0


def test_travel_time_at_25_km_per_hour():
    assert travel_minutes(25) == 60


def test_eta_rounds_up_only_when_needed():
    assert eta_minutes(10, 0) == 10
    assert eta_minutes(10, 5.0) == 15
    assert eta_minutes(10, 5.01) == 16


def test_d0001_is_30_minutes_for_a_bengaluru_test_user(api, login):
    menu = api.get("/api/restaurants/R001/menu", headers=login(diet="veg", city="Bengaluru")).json()
    dish = next(d for d in menu["dishes"] if d["id"] == "D0001")
    assert dish["prep_minutes"] == 10
    assert dish["eta_minutes"] == 30
    assert menu["restaurant"]["distance_km"] == pytest.approx(8.11, abs=0.02)
    assert menu["restaurant"]["travel_minutes"] == pytest.approx(19.5, abs=0.1)
    assert menu["eta_is_approximate"] is True
