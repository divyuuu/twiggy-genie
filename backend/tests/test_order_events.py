"""GET /api/orders/{id}/events: the server pushes each change of an order to the browser."""

import socket
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack, contextmanager

import httpx2
import pytest

from tests.conftest import BACKEND, error_code
from tests.genie import parse
from tests.ordering import cancel, login_headers, ok, ordered, refused, track
from tests.test_orders import make_older

POOL_SIZE = 5  # As in app/core/db.py.

# Stops itself as Render does it, with SIGTERM, when the test closes its input.
STOPPABLE_SERVER = """
import signal, sys, threading, uvicorn
def stop():
    sys.stdin.read()
    signal.raise_signal(signal.SIGTERM)
threading.Thread(target=stop, daemon=True).start()
uvicorn.run("app.main:app", port=int(sys.argv[1]), log_level="warning")
"""


@pytest.fixture(autouse=True)
def quick_checks(monkeypatch):
    from app.services import order_events

    monkeypatch.setattr(order_events, "CHECK_SECONDS", 0.1)
    return order_events


@contextmanager
def following(client, headers, order_id):
    """Open the stream. Yields each piece as it arrives: an event or a ping."""
    path = f"/api/orders/{order_id}/events"
    # Reading fails if nothing at all arrives for five seconds.
    with client.stream("GET", path, headers=headers, timeout=5) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-accel-buffering"] == "no"
        yield pieces(response)


def pieces(response):
    buffer = ""
    for text in response.iter_text():
        buffer += text
        while "\n\n" in buffer:
            piece, buffer = buffer.split("\n\n", 1)
            yield piece
    assert buffer == ""


def next_order(stream):
    for piece in stream:
        for name, data in parse(piece):
            assert name == "order"
            return data
    raise AssertionError("the stream ended")


def rest(stream):
    """Everything until the server ends the stream."""
    return [data["status"] for piece in stream for _, data in parse(piece)]


def test_the_first_event_comes_at_once_and_equals_the_normal_answer(
    api, login, quick_checks, monkeypatch
):
    monkeypatch.setattr(quick_checks, "CHECK_SECONDS", 60)
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        assert next_order(stream) == ok(track(api, headers, order_id))


def test_every_change_is_pushed_once_and_the_stream_ends_after_delivery(api, login):
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        assert next_order(stream)["status"] == "PLACED"
        for seconds, status in [(21, "ACCEPTED"), (40, "PREPARING"), (90, "OUT_FOR_DELIVERY")]:
            make_older(order_id, seconds)
            pushed = next_order(stream)
            assert pushed["status"] == status
            assert pushed == ok(track(api, headers, order_id))
        make_older(order_id, 150)
        assert rest(stream) == ["DELIVERED"]


def test_a_cancel_from_another_request_arrives_and_ends_the_stream(api, login):
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        assert next_order(stream)["can_cancel"] is True
        cancelled = ok(cancel(api, headers, order_id))
        assert next_order(stream) == cancelled
        assert rest(stream) == []


@pytest.mark.parametrize("status", ["DELIVERED", "CANCELLED"])
def test_an_order_that_is_over_gives_one_event(api, login, status):
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    if status == "CANCELLED":
        ok(cancel(api, headers, order_id))
    else:
        make_older(order_id, 301)
    with following(api, headers, order_id) as stream:
        assert rest(stream) == [status]


def test_another_users_order_looks_like_one_that_does_not_exist(api, login):
    owner, stranger = login(), login()
    order_id = ordered(api, owner)["order_id"]
    theirs = api.get(f"/api/orders/{order_id}/events", headers=stranger)
    refused(theirs, "NOT_FOUND")
    for unknown in (str(uuid.uuid4()), "x", "%00"):
        response = api.get(f"/api/orders/{unknown}/events", headers=stranger)
        assert (response.status_code, response.json()) == (404, theirs.json())


def test_the_user_comes_only_from_the_token_in_the_header(api, login):
    headers = login()
    path = f"/api/orders/{ordered(api, headers)['order_id']}/events"
    token = headers["Authorization"].removeprefix("Bearer ")
    for params in ({}, {"token": token}, {"access_token": token}):
        response = api.get(path, params=params)
        assert response.status_code == 401
        assert error_code(response) == "UNAUTHENTICATED"


def test_more_open_streams_than_connections_do_not_block_a_normal_request(api, login):
    headers = login()
    order_ids = [ordered(api, headers)["order_id"] for _ in range(2)]
    with ExitStack() as opened:
        streams = [
            opened.enter_context(following(api, headers, order_ids[number % 2]))
            for number in range(3 * POOL_SIZE)
        ]
        for stream in streams:
            assert next_order(stream)["status"] == "PLACED"
        for _ in range(20):  # While the streams make their own checks.
            ok(api.get("/api/cart", headers=headers, timeout=3))
            time.sleep(0.05)
        # And every one of them still works.
        for order_id in order_ids:
            ok(cancel(api, headers, order_id))
        for stream in streams:
            assert rest(stream) == ["CANCELLED"]


def test_pings_keep_a_quiet_stream_open(api, login, monkeypatch):
    from app.agent import stream as sse

    assert sse.PING_SECONDS <= 15
    # Longer than the time between two checks, so a check must not put the ping off.
    monkeypatch.setattr(sse, "PING_SECONDS", 0.3)
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        next_order(stream)
        started = time.monotonic()
        assert [next(stream) for _ in range(3)] == [": ping"] * 3
        assert time.monotonic() - started < 2


def test_the_stream_ends_after_ten_minutes(api, login, quick_checks, monkeypatch):
    assert quick_checks.MAX_SECONDS == 600
    monkeypatch.setattr(quick_checks, "MAX_SECONDS", 0.5)
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        assert rest(stream) == ["PLACED"]


@pytest.fixture
def lookups(monkeypatch):
    """The order ids that were read from the database."""
    from app.services import orders

    seen, track_order = [], orders.track_order

    async def counted(session, profile, order_id):
        seen.append(order_id)
        return await track_order(session, profile, order_id)

    monkeypatch.setattr(orders, "track_order", counted)
    return seen


def test_nothing_is_checked_after_the_browser_is_gone(api, login, lookups):
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        next_order(stream)
        time.sleep(0.5)
        assert len(lookups) >= 3
    time.sleep(0.3)
    stopped_at = len(lookups)
    time.sleep(0.5)
    assert len(lookups) == stopped_at


def test_browsers_that_leave_in_the_middle_of_a_check_leave_no_connection_behind(
    api, login, quick_checks, monkeypatch
):
    monkeypatch.setattr(quick_checks, "CHECK_SECONDS", 0)
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    for number in range(4 * POOL_SIZE):
        with following(api, headers, order_id) as stream:
            next_order(stream)
            time.sleep(number / 1000)
    for _ in range(2 * POOL_SIZE):
        ok(track(api, headers, order_id))


def test_a_failed_check_ends_the_stream_so_that_the_browser_can_ask(api, login, monkeypatch):
    from app.services import orders

    headers = login()
    order_id = ordered(api, headers)["order_id"]
    with following(api, headers, order_id) as stream:
        next_order(stream)

        async def broken(*args):
            raise OSError("the database is away")

        monkeypatch.setattr(orders, "track_order", broken)
        assert rest(stream) == []


def test_an_open_stream_does_not_hold_up_a_shutdown(seeded):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-c", STOPPABLE_SERVER, str(port)], cwd=BACKEND, stdin=subprocess.PIPE
    )
    try:
        with httpx2.Client(base_url=f"http://127.0.0.1:{port}", timeout=15) as client:
            wait_until_it_answers(client, server)
            headers = login_headers(client)
            order_id = ordered(client, headers)["order_id"]
            with following(client, headers, order_id) as stream:
                next_order(stream)
                started = time.monotonic()
                server.stdin.close()
                assert rest(stream) == []  # A normal end, not a broken connection.
                server.wait(timeout=10)
                assert time.monotonic() - started < 8
    finally:
        server.kill()
        server.wait(timeout=10)


def wait_until_it_answers(client, server):
    deadline = time.monotonic() + 30
    while True:
        try:
            if client.get("/health").is_success:
                return
        except httpx2.TransportError:
            pass
        assert server.poll() is None and time.monotonic() < deadline, "did not start"
        time.sleep(0.1)
