"""The time of day in India is a hint for suggestions, and never more than that."""

from datetime import UTC, datetime, timedelta

import pytest

from app.agent import daytime
from tests.dataset import CENTRES, DISHES, RESTAURANT, RESTAURANTS, safe_dishes
from tests.fake_model import say, use
from tests.genie import send, show_preview, visitor
from tests.ordering import cart, order_count

DISH = {d["id"]: d for d in DISHES}


@pytest.fixture
def user(login):
    return visitor(login)


def in_india(hour, minute=0):
    """That time in India, as the server's clock has it: in UTC, which is 5:30 behind."""
    return datetime(2026, 12, 27, hour, minute, tzinfo=UTC) - timedelta(hours=5, minutes=30)


@pytest.fixture
def clock(monkeypatch):
    def set_to(hour, minute=0):
        monkeypatch.setattr(daytime, "now", lambda: in_india(hour, minute))

    return set_to


def time_notes(body):
    notes = [m["content"] for m in body["messages"] if m["role"] == "system"]
    return [line for note in notes for line in note.split("\n") if "time of day" in line]


# The part of the day.


@pytest.mark.parametrize(
    ("hour", "minute", "name"),
    [
        (4, 59, "late night"), (5, 0, "breakfast"),
        (10, 59, "breakfast"), (11, 0, "lunch"),
        (15, 59, "lunch"), (16, 0, "snack"),
        (18, 59, "snack"), (19, 0, "dinner"),
        (22, 59, "dinner"), (23, 0, "late night"),
        (23, 59, "late night"), (0, 0, "late night"),
    ],
)  # fmt: skip
def test_every_border_hour(clock, hour, minute, name):
    clock(hour, minute)
    assert daytime.part_of_day().name == name


@pytest.mark.parametrize("month", [1, 7])
def test_the_server_runs_in_utc_and_india_has_no_daylight_saving(monkeypatch, month):
    for minute, name in ((29, "late night"), (30, "breakfast")):
        moment = datetime(2026, month, 1, 23, minute, tzinfo=UTC)
        monkeypatch.setattr(daytime, "now", lambda moment=moment: moment)
        assert daytime.part_of_day().name == name


def test_the_real_clock_works():
    assert daytime.now().utcoffset() is not None
    assert daytime.part_of_day() in daytime.PARTS


def test_only_cuisines_from_the_data():
    known = {r["cuisine"] for r in RESTAURANTS}
    for part in daytime.PARTS:
        assert part.cuisines and set(part.cuisines) <= known
        assert len(set(part.cuisines)) == len(part.cuisines)


@pytest.mark.parametrize("city", CENTRES)
@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_every_part_of_the_day_has_food_for_everyone(city, diet):
    sold = {RESTAURANT[d["restaurant_id"]]["cuisine"] for d in safe_dishes(diet, city)}
    for part in daytime.PARTS:
        assert sold & set(part.cuisines), part.name


# What the model gets.


@pytest.mark.parametrize("hour", [8, 13, 17, 20, 2])
def test_the_note_reaches_the_model(api, model, user, clock, hour):
    clock(hour)
    model.plays([say("How about a dosa or a biryani?")])
    send(api, user, "something nice")
    [note] = time_notes(model.requests[-1])
    part = daytime.part_of_day()
    assert part.name in note
    assert all(cuisine in note for cuisine in part.cuisines)


def test_the_newest_note_has_the_present_time(api, model, user, clock):
    model.plays([say("Hello!")], [say("Hello again!")])
    clock(22, 59)
    send(api, user, "hi")
    clock(23)
    send(api, user, "hi again")
    first, second = time_notes(model.requests[-1])
    assert "dinner" in first and "late night" in second
    # The earlier part of the conversation stays the same, so the API can still cache it.
    assert time_notes(model.requests[0]) == [first]


def test_the_cached_part_does_not_change_with_the_time(api, model, login, clock):
    model.always([say("Hello!")])
    for hour in (8, 13, 17, 20, 2):
        clock(hour)
        send(api, visitor(login), "hi")
    cached = [(body["system"], body["tools"]) for body in model.requests]
    assert len(cached) == 5
    assert all(each == cached[0] for each in cached)


# Only a hint.


@pytest.mark.parametrize("hour", [8, 2])
def test_a_named_dish_is_still_searched_by_its_name(api, model, user, clock, hour):
    clock(hour)
    model.plays([use("search_restaurants", query="noodles", let_user_choose=True)])
    turn = send(api, user, "I want noodles")
    asked = turn.one("tool_start")["input"]
    assert asked["query"] == "noodles" and "cuisine" not in asked
    options = turn.one("options")["options"]
    assert all("Noodles" in DISH[option["dish_id"]]["name"] for option in options)


@pytest.mark.parametrize("hour", [8, 13, 17, 20, 2])
def test_a_suggestion_keeps_diet_and_allergens(api, model, login, clock, hour):
    user = visitor(login, diet="jain", allergens=["dairy"], city="Bengaluru")
    clock(hour)
    safe = {d["id"] for d in safe_dishes("jain", "Bengaluru", ["dairy"])}
    for cuisine in daytime.part_of_day().cuisines:
        model.plays([use("search_restaurants", cuisine=cuisine, let_user_choose=True)])
        model.always([say("That is all I found.")])  # Without two restaurants there are no cards.
        turn = send(api, user, "what should I eat now?")
        found = turn.one("tool_result")["output"]["restaurants"]
        assert {dish["id"] for place in found for dish in place["dishes"]} <= safe
        assert cart(api, user)["items"] == []


def test_the_time_may_change_between_the_preview_and_the_yes(api, model, user, clock):
    clock(22, 59)
    show_preview(api, user, model)
    clock(23)
    assert order_count(user) == 0
    assert send(api, user, "yes").one("order")
    assert order_count(user) == 1
