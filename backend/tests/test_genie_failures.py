"""Broken models, lost browsers, busy users and limits. No failure may order or claim an order."""

import asyncio
import contextlib
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from tests.conftest import error_code, query
from tests.fake_model import api_error, events, pushy, say, streamed, use
from tests.genie import (
    Turn,
    parse,
    post_message,
    press_confirm,
    read_chat,
    send,
    show_preview,
    visitor,
)
from tests.ordering import add, cart, ok, order_count, quantities, track


@pytest.fixture
def user(login):
    return visitor(login)


@pytest.fixture
def limits(monkeypatch):
    """Change a setting for one test."""
    from app.core.config import settings

    return lambda **values: [monkeypatch.setattr(settings, k, v) for k, v in values.items()]


# The model fails.

STARTED = events([say("I will order that")])
OVERLOADED = (
    b'event: error\ndata: {"type": "error", "error": '
    b'{"type": "overloaded_error", "message": "a secret detail from the provider"}}\n\n'
)
BAD_JSON = [
    part.replace(b'\\"dish_id\\"', b'\\"dish_id')
    for part in events([use("add_to_cart", dish_id="D0002")])
]

FAILURES = {
    "wrong key": api_error(401, "authentication_error"),
    "no credit": api_error(400, "invalid_request_error"),
    "rate limit": api_error(429, "rate_limit_error"),
    "server error": api_error(500),
    "overloaded": api_error(529, "overloaded_error"),
    "no connection": httpx2.ConnectError("a secret detail from the provider"),
    "timeout": httpx2.ReadTimeout("a secret detail from the provider"),
    "error in the middle": streamed([*STARTED[:3], OVERLOADED]),
    "cut off in the middle": streamed(STARTED[:3]),
    "not a stream": httpx2.Response(200, text="<html>a secret detail from the provider</html>"),
}


def failure(name):
    """A new response each time: a stream can be read only once."""
    reply = FAILURES[name]
    if isinstance(reply, Exception):
        return reply
    headers = {k: v for k, v in reply.headers.items() if k != "content-length"}
    return httpx2.Response(reply.status_code, headers=headers, content=reply.content)


@pytest.mark.parametrize("name", FAILURES)
def test_the_model_fails(api, model, user, name):
    ok(add(api, user, "D0001"))
    model.always(lambda body: failure(name))
    turn = send(api, user, "yes, order it")
    assert turn.one("error")["code"] == "GENIE_UNAVAILABLE"
    assert "secret" not in turn.raw
    assert "Nothing was ordered" in turn.text
    assert order_count(user) == 0
    assert quantities(cart(api, user)) == {"D0001": 1}
    # The next message works, and the history is still in order.
    model.always([say("Hello again!")])
    assert send(api, user, "hello?").text == "Hello again!"


@pytest.mark.parametrize("name", FAILURES)
def test_the_model_fails_after_a_tool_call(api, model, user, name):
    model.plays([use("add_to_cart", dish_id="D0001")])
    model.always(lambda body: failure(name))
    turn = send(api, user, "a dosa please")
    assert turn.one("error")
    assert turn.one("cart")["total"] == 343
    assert turn.one("done")["waiting_for"] is None
    model.always(pushy)
    send(api, user, "yes")
    assert order_count(user) == 0


def test_a_short_failure_is_tried_again(api, model, user):
    busy = httpx2.Response(529, json={"error": {}}, headers={"retry-after-ms": "10"})
    model.plays(busy, [say("Hello!")])
    assert send(api, user, "hi").text == "Hello!"


@pytest.mark.parametrize(
    "reply",
    [
        streamed(events([use("add_to_cart", dish_id="D0002")], stop_reason="max_tokens")),
        streamed(events([use("add_to_cart", dish_id="D0002")], stop_reason="refusal")),
        streamed(events([say("I will"), use("add_to_cart", dish_id="D0002")], "refusal")),
        streamed(events([])),
        streamed(events([say("  \n ")])),
        streamed(BAD_JSON),
    ],
    ids=["too long", "refusal", "refusal after text", "nothing", "only spaces", "bad json"],
)
def test_a_reply_that_cannot_be_used(api, model, user, reply):
    """A cut-off tool call never runs, because its arguments could be incomplete."""
    model.plays(reply)
    turn = send(api, user, "add the chicken")
    assert turn.text.strip()
    assert cart(api, user)["items"] == []
    model.always([say("Hello again!")])
    assert send(api, user, "hello?").text == "Hello again!"


def test_a_model_that_never_finishes(api, model, user, limits):
    limits(genie_turn_seconds=1)
    model.plays([use("add_to_cart", dish_id="D0001")])

    async def hangs(body):
        await asyncio.sleep(30)

    model.always(hangs)
    start = time.monotonic()
    turn = send(api, user, "a dosa please")
    assert time.monotonic() - start < 10
    assert turn.one("error")["code"] == "GENIE_UNAVAILABLE"
    model.always([say("Hello again!")])
    assert send(api, user, "hello?").text == "Hello again!"
    assert order_count(user) == 0


def test_without_a_key_only_the_chat_stops(api, model, user, limits):
    show_preview(api, user, model)
    calls = len(model.requests)
    limits(genie_llm_key=type("NoKey", (), {"get_secret_value": lambda self: ""})())
    assert api.get("/health").status_code == 200
    assert send(api, user, "yes").one("order")
    turn = send(api, user, "one more please")
    assert turn.one("error")["code"] == "GENIE_UNAVAILABLE"
    assert len(model.requests) == calls


# A tool fails.


@pytest.fixture
def broken_tool(monkeypatch):
    """broken_tool(name, before=True) makes that tool crash before or after it does its work."""
    from app.mcp import server

    real = server._run

    def install(name, *, before, times=100):
        left = [times]

        async def run(tool, arguments):
            if tool != name or left[0] == 0:
                return await real(tool, arguments)
            left[0] -= 1
            if not before:
                with contextlib.suppress(Exception):
                    await real(tool, arguments)
            raise RuntimeError("a secret detail from the database")

        monkeypatch.setattr(server, "_run", run)

    return install


def test_a_tool_crashes(api, model, user, broken_tool, caplog):
    broken_tool("search_restaurants", before=True)
    model.plays([use("search_restaurants")], [say("The search is not working right now.")])
    turn = send(api, user, "dosa")
    assert ("search_restaurants", "INTERNAL_ERROR") in turn.tools
    for text in (turn.raw, str(model.requests), caplog.text):
        assert "secret" not in text and "Traceback" not in text
    assert "RuntimeError" in caplog.text  # Enough to find the problem.


def test_the_order_is_saved_but_the_answer_is_lost(api, model, user, broken_tool):
    show_preview(api, user, model)
    broken_tool("place_order", before=False, times=1)
    order = send(api, user, "yes").one("order")
    assert order_count(user) == 1
    assert ok(track(api, user, order["order_id"]))["status"] == "PLACED"


def test_trying_again_is_not_a_second_yes(api, model, login, broken_tool):
    """The first call asks for an approval, but its answer is lost, so our code repeats it."""
    user = visitor(login, budget=300)
    show_preview(api, user, model)  # Rs 343
    broken_tool("place_order", before=False, times=1)
    turn = send(api, user, "yes")
    assert turn.tools == [("place_order", "INTERNAL_ERROR"), ("place_order", "APPROVAL_REQUIRED")]
    assert turn.one("approval")["approvals"] == ["over_budget"]
    assert order_count(user) == 0
    assert send(api, user, "yes").one("order")


def test_placing_the_order_keeps_failing(api, model, user, broken_tool, monkeypatch):
    show_preview(api, user, model)
    broken_tool("place_order", before=True, times=2)
    turn = send(api, user, "yes")
    assert turn.all("order") == []
    assert turn.one("error")
    assert "placed!" not in turn.text.lower()
    assert order_count(user) == 0
    # The same id is safe to try again: it can never order twice.
    assert send(api, user, "yes").one("order")
    assert order_count(user) == 1


def test_the_order_is_saved_and_every_answer_is_lost(api, model, user, broken_tool):
    show_preview(api, user, model)
    broken_tool("place_order", before=False, times=2)
    turn = send(api, user, "yes")
    # The second try could not know either. Genie must not guess in either direction.
    assert turn.all("order") == []
    assert "not sure" in turn.text
    assert send(api, user, "yes").one("order")
    assert order_count(user) == 1


def test_time_runs_out_while_ordering(api, model, user, limits, monkeypatch):
    """The order may or may not exist, so Genie must not say that nothing was ordered."""
    from app.mcp import server

    show_preview(api, user, model)
    limits(genie_turn_seconds=1)
    real = server._run

    async def too_slow(tool, arguments):
        result = await real(tool, arguments)
        await asyncio.sleep(5 if tool == "place_order" else 0)
        return result

    monkeypatch.setattr(server, "_run", too_slow)
    turn = send(api, user, "yes")
    assert "not sure" in turn.text and "Nothing was ordered" not in turn.text
    monkeypatch.setattr(server, "_run", real)
    assert send(api, user, "yes").one("order")
    assert order_count(user) == 1


# The browser goes away.


def wait_until_idle(api, headers):
    deadline = time.monotonic() + 10
    while (chat := read_chat(api, headers))["busy"]:
        assert time.monotonic() < deadline, "the turn never finished"
        time.sleep(0.05)
    return chat


def test_a_browser_that_disconnects_before_the_preview(base_url, api, model, user):
    gone = threading.Event()

    async def after_the_browser_left(body):
        while not gone.is_set():
            await asyncio.sleep(0.02)
        return [use("preview_order")]

    model.plays([say("One moment."), use("add_to_cart", dish_id="D0001")], after_the_browser_left)
    body = {"message": "a dosa please"}
    with (
        httpx2.Client(base_url=base_url, headers=user, timeout=15) as client,
        client.stream("POST", "/api/genie/messages", json=body) as response,
    ):
        for line in response.iter_lines():
            if line == "event: cart":
                break
    time.sleep(0.5)
    gone.set()
    chat = wait_until_idle(api, user)
    # The turn finished and was saved, but nobody saw this preview.
    assert chat["messages"][0]["card"]["type"] == "preview"
    assert chat["waiting_for"] is None
    shown = chat["messages"][0]["card"]["data"]["confirmation_id"]
    reply = api.post("/api/genie/confirm", json={"confirmation_id": shown}, headers=user)
    assert error_code(reply) == "CONFIRMATION_INVALID"
    model.always(pushy)
    send(api, user, "yes")
    assert order_count(user) == 0


def test_a_browser_that_disconnects_while_ordering(base_url, api, model, user):
    show_preview(api, user, model)
    with (
        httpx2.Client(base_url=base_url, headers=user, timeout=15) as client,
        client.stream("POST", "/api/genie/messages", json={"message": "yes"}),
    ):
        pass
    chat = wait_until_idle(api, user)
    assert order_count(user) == 1
    assert chat["messages"][-1]["card"]["type"] == "order"


# Two messages at the same time.


def test_a_second_message_while_genie_answers(base_url, api, model, user):
    started, finish = threading.Event(), threading.Event()

    async def slowly(body):
        started.set()
        while not finish.is_set():
            await asyncio.sleep(0.02)
        return [say("Hello!")]

    model.plays(slowly)
    replies = []

    def first():
        with httpx2.Client(base_url=base_url, timeout=15) as client:
            replies.append(post_message(client, user, "first"))

    thread = threading.Thread(target=first)
    thread.start()
    assert started.wait(10)
    second = post_message(api, user, "second")
    assert (second.status_code, error_code(second)) == (409, "BUSY")
    assert read_chat(api, user)["busy"] is True
    finish.set()
    thread.join(10)
    assert Turn(replies[0]).text == "Hello!"
    assert [m["text"] for m in read_chat(api, user)["messages"]] == ["first"]
    model.plays([say("Hello!")])
    send(api, user, "third")


def test_a_turn_that_died_does_not_lock_the_user_out(api, model, user):
    show_preview(api, user, model)
    # As if the server had stopped in the middle of a turn, a while ago.
    query("update genie_chats set busy_until = now() - interval '1 second'")
    assert send(api, user, "yes").one("order")


def test_a_turn_that_died_leaves_no_preview_behind(api, model, user, monkeypatch):
    """The user moved on to another message, so a later yes is not a yes to that preview."""
    from app.agent import store

    async def dies(*args):
        raise RuntimeError("the server stopped here")

    show_preview(api, user, model)
    model.plays([say("They do have naan. Shall I add one?")])
    with monkeypatch.context() as patch:
        patch.setattr(store, "finish", dies)
        send(api, user, "do they have naan?")
    query("update genie_chats set busy_until = now() - interval '1 second'")
    model.always(pushy)
    send(api, user, "yes")
    assert order_count(user) == 0


def test_many_users_at_once(base_url, api, model, login):
    """More open streams than database connections. None may hold one while the model thinks."""
    users = [visitor(login) for _ in range(12)]
    release = threading.Event()
    waiting = []

    async def slowly(body):
        waiting.append(1)
        while not release.is_set():
            await asyncio.sleep(0.02)
        return [say("Hello!")]

    model.always(slowly)

    async def run():
        async with httpx2.AsyncClient(base_url=base_url, timeout=30) as client:
            chats = [
                asyncio.create_task(
                    client.post("/api/genie/messages", json={"message": "hi"}, headers=user)
                )
                for user in users
            ]
            async with asyncio.timeout(20):
                while len(waiting) < len(users):
                    await asyncio.sleep(0.02)
                health = await client.get("/health")
            release.set()
            return health, await asyncio.gather(*chats)

    health, replies = asyncio.run(run())
    assert health.status_code == 200
    assert all(Turn(reply).text == "Hello!" for reply in replies)


# At most 12 tool calls for one message.


def test_a_model_that_never_stops_calling_tools(api, model, user):
    model.always([use("view_cart")])
    turn = send(api, user, "hi")
    assert len(turn.tools) == 12
    assert len(model.requests) == 12
    assert "one message" in turn.text
    model.always([say("Hello again!")])
    assert send(api, user, "hello?").text == "Hello again!"


def test_many_calls_in_one_reply(api, model, user):
    model.always([use("add_to_cart", dish_id="D0001") for _ in range(30)])
    turn = send(api, user, "dosas")
    assert len(turn.tools) == 12
    assert quantities(cart(api, user)) == {"D0001": 12}
    assert len(model.requests) == 1


def test_refused_calls_count_too(api, model, user):
    model.always(pushy)
    assert len(send(api, user, "yes").tools) == 12


# Rate limits.


@pytest.fixture
def clock(monkeypatch):
    """The time that the limits see. It starts early in a minute of its own, far from today."""
    from app.agent import limits

    class Clock:
        now = datetime(2031, 5, 4, 10, 30, 5, tzinfo=UTC)

    query("delete from genie_usage where starts_at > '2031-01-01'")
    monkeypatch.setattr(limits, "now", lambda: Clock.now)
    return Clock


def rejected(reply):
    assert (reply.status_code, error_code(reply)) == (429, "RATE_LIMITED")
    return reply.json()["error"]["details"]["retry_after_seconds"]


def test_messages_per_minute(api, model, user, limits, clock):
    limits(genie_user_messages_per_minute=2)
    model.always([say("Hello!")])
    send(api, user, "one")
    send(api, user, "two")
    assert rejected(post_message(api, user, "three")) == 55
    assert len(model.requests) == 2
    clock.now += timedelta(minutes=1)
    send(api, user, "three")


def test_messages_per_day(api, model, user, limits, clock):
    limits(genie_user_messages_per_day=2)
    model.always([say("Hello!")])
    send(api, user, "one")
    clock.now += timedelta(hours=2)
    send(api, user, "two")
    clock.now += timedelta(hours=2)
    assert rejected(post_message(api, user, "three")) > 9 * 3600
    clock.now += timedelta(hours=10)  # The next day.
    send(api, user, "three")


@pytest.mark.parametrize("refuses", ["user", "ip"])
def test_a_refused_message_does_not_use_up_the_day(api, model, user, limits, clock, refuses):
    limits(**{f"genie_{refuses}_messages_per_minute": 1}, genie_user_messages_per_day=2)
    model.always([say("Hello!")])
    send(api, user, "one")
    for _ in range(5):
        rejected(post_message(api, user, "again"))
    clock.now += timedelta(minutes=1)
    send(api, user, "two")


@pytest.mark.parametrize("setting", ["genie_ip_messages_per_minute", "genie_ip_messages_per_day"])
def test_many_users_from_one_address(api, model, login, limits, clock, setting):
    limits(**{setting: 2})
    model.always([say("Hello!")])
    same = {"CF-Connecting-IP": "203.0.113.7"}
    send(api, login() | same, "one")
    send(api, login() | same, "two")
    rejected(post_message(api, login() | same, "three"))
    send(api, login() | {"CF-Connecting-IP": "203.0.113.8"}, "from elsewhere")


def test_one_ipv6_network_is_one_address(api, model, login, limits, clock):
    """A home connection has a whole /64, so a single address would mean nothing."""
    limits(genie_ip_messages_per_minute=1)
    model.always([say("Hello!")])
    send(api, login() | {"CF-Connecting-IP": "2001:db8:1:2::1"}, "one")
    rejected(post_message(api, login() | {"CF-Connecting-IP": "2001:db8:1:2:9::5"}, "two"))
    send(api, login() | {"CF-Connecting-IP": "2001:db8:1:3::1"}, "elsewhere")


def test_other_headers_cannot_change_the_address(api, model, login, limits, clock):
    limits(genie_ip_messages_per_minute=1)
    model.always([say("Hello!")])
    real = {"CF-Connecting-IP": "198.51.100.1"}
    send(api, login() | real, "one")
    faked = {"X-Forwarded-For": "1.2.3.4", "X-Real-IP": "1.2.3.4", "True-Client-IP": "1.2.3.4"}
    rejected(post_message(api, login() | real | faked, "two"))


def test_the_address_is_not_stored(api, model, login):
    model.plays([say("Hello!")])
    send(api, login() | {"CF-Connecting-IP": "192.0.2.77"}, "hi")
    assert "192.0.2" not in str(query("select * from genie_usage"))


def test_the_confirm_button_works_at_the_rate_limit(api, model, user, limits):
    shown = show_preview(api, user, model).one("preview")["confirmation_id"]
    limits(genie_user_messages_per_minute=0)
    rejected(post_message(api, user, "yes"))
    assert press_confirm(api, user, shown).one("order")


# The daily spend cap.


def spent():
    """On the latest day of the test clock, in millionths of a dollar."""
    rows = query(
        "select used from genie_usage where name = 'spend' and starts_at > '2031-01-01' "
        "order by starts_at desc limit 1"
    )
    return rows[0]["used"] if rows else 0


def test_the_cost_of_a_reply(api, model, user, clock):
    usage = {
        "input_tokens": 1000,
        "cache_creation_input_tokens": 4000,
        "cache_read_input_tokens": 20000,
        "output_tokens": 600,
    }
    model.plays(streamed(events([say("Hello!")], usage=usage)))
    send(api, user, "hi")
    # 1000 x 0.10 + 4000 x 0.125 + 20000 x 0.01 + 600 x 0.50.
    assert spent() == 100 + 500 + 200 + 300


def test_a_long_prompt_costs_more(api, model, user, clock):
    usage = {"input_tokens": 1, "cache_read_input_tokens": 100_000, "output_tokens": 1000}
    model.plays(streamed(events([say("Hello!")], usage=usage)))
    send(api, user, "hi")
    assert spent() == pytest.approx(0.5 + 5000 + 2500, abs=1)


def test_an_unknown_model_counts_as_an_expensive_one(api, model, user, clock, limits):
    limits(genie_model="claude-something-new")
    model.plays(streamed(events([say("Hello!")], usage={"input_tokens": 1000})))
    send(api, user, "hi")
    assert spent() >= 10_000


def test_the_cap_stops_the_model(api, model, user, clock, limits):
    limits(genie_daily_spend_usd=0.000001)
    turn = send(api, user, "a dosa please")
    assert turn.one("error")["code"] == "SPEND_CAP_REACHED"
    assert "today" in turn.text
    assert model.requests == []
    assert spent() == 0


def test_the_cap_stops_a_turn_in_the_middle(api, model, user, clock, limits):
    limits(genie_daily_spend_usd=0.05)
    expensive = events([use("add_to_cart", dish_id="D0001")], usage={"output_tokens": 100_000})
    model.plays(streamed(expensive))
    turn = send(api, user, "a dosa please")
    assert turn.one("error")["code"] == "SPEND_CAP_REACHED"
    assert len(model.requests) == 1
    assert quantities(cart(api, user)) == {"D0001": 1}  # The cart is kept.


def test_a_preview_can_still_be_confirmed_after_the_cap(api, model, user, clock, limits):
    show_preview(api, user, model)
    limits(genie_daily_spend_usd=0)
    assert send(api, user, "yes").one("order")


def test_the_cap_starts_again_the_next_day(api, model, user, clock, limits):
    limits(genie_daily_spend_usd=0.05)
    model.plays(streamed(events([say("Hello!")], usage={"output_tokens": 100_000})))
    send(api, user, "one")
    assert send(api, user, "two").one("error")["code"] == "SPEND_CAP_REACHED"
    clock.now += timedelta(days=1)
    model.plays([say("Good morning!")])
    assert send(api, user, "three").text == "Good morning!"


def test_calls_at_the_same_time_cannot_pass_the_cap_together(
    base_url, api, model, login, clock, limits
):
    """Each call books its highest possible cost first, so ten at once cannot all fit."""
    users = [visitor(login) for _ in range(10)]
    model.always([say("Hello!")])
    send(api, users[0], "hi")
    booked = model.requests[0]["max_tokens"] * 0.5  # At least the longest possible answer.
    limits(genie_daily_spend_usd=(spent() + 3.5 * booked) / 1_000_000)

    async def slowly(body):
        await asyncio.sleep(1)
        return [say("Hello!")]

    model.always(slowly)

    async def run():
        async with httpx2.AsyncClient(base_url=base_url, timeout=30) as client:
            sends = [
                client.post("/api/genie/messages", json={"message": "hi"}, headers=user)
                for user in users
            ]
            return await asyncio.gather(*sends)

    names = [dict(parse(reply.text)) for reply in asyncio.run(run())]
    assert 1 <= sum("error" not in events for events in names) <= 3


def test_a_call_that_the_provider_refused_costs_nothing(api, model, user, clock):
    model.always(lambda body: api_error(400, "invalid_request_error"))
    send(api, user, "hi")
    assert spent() == 0


def test_a_call_that_broke_off_stays_booked(api, model, user, clock):
    """We cannot know what it cost, so the cap assumes the worst."""
    model.always(lambda body: failure("cut off in the middle"))
    send(api, user, "hi")
    assert spent() >= model.requests[0]["max_tokens"] * 0.5
