import socket
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager

import httpx2
import pytest

from tests.conftest import BACKEND, query
from tests.ordering import cancel, login_headers, ok, order_count, ordered, refused, track

# Seconds since the order was placed, and the status that belongs to it.
STAGES = [
    (0, "PLACED"),
    (15, "PLACED"),
    (21, "ACCEPTED"),
    (55, "ACCEPTED"),
    (61, "PREPARING"),
    (145, "PREPARING"),
    (151, "OUT_FOR_DELIVERY"),
    (295, "OUT_FOR_DELIVERY"),
    (301, "DELIVERED"),
    (86400, "DELIVERED"),
]


def make_older(order_id, seconds):
    query(
        "update orders set placed_at = placed_at - make_interval(secs => $2) where id = $1",
        uuid.UUID(order_id),
        float(seconds),
    )


@pytest.mark.parametrize(("seconds", "status"), STAGES)
def test_status_follows_the_time_since_the_order(api, login, seconds, status):
    headers = login()
    order = ordered(api, headers)
    assert order["status"] == "PLACED"
    make_older(order["order_id"], seconds)
    assert ok(track(api, headers, order["order_id"]))["status"] == status


@pytest.mark.parametrize("seconds", [0, 55])
def test_cancel_before_preparing(api, login, seconds):
    headers = login()
    order = ordered(api, headers)
    assert order["can_cancel"] is True
    make_older(order["order_id"], seconds)
    cancelled = ok(cancel(api, headers, order["order_id"]))
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["can_cancel"] is False
    # Time does not bring it back.
    make_older(order["order_id"], 400)
    assert ok(track(api, headers, order["order_id"]))["status"] == "CANCELLED"


@pytest.mark.parametrize("seconds", [61, 151, 301])
def test_no_cancel_from_preparing_on(api, login, seconds):
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    make_older(order_id, seconds)
    before = ok(track(api, headers, order_id))
    assert before["can_cancel"] is False
    refused(cancel(api, headers, order_id), "CANNOT_CANCEL")
    assert ok(track(api, headers, order_id)) == before


def test_cancelling_twice(api, login):
    headers = login()
    order_id = ordered(api, headers)["order_id"]
    first = ok(cancel(api, headers, order_id))
    refused(cancel(api, headers, order_id), "CANNOT_CANCEL")
    assert ok(track(api, headers, order_id))["cancelled_at"] == first["cancelled_at"]


def test_another_users_order_looks_like_one_that_does_not_exist(api, login):
    owner, stranger = login(), login()
    order_id = ordered(api, owner)["order_id"]
    for call in (track, cancel):
        response = call(api, stranger, order_id)
        refused(response, "NOT_FOUND")
        assert response.json() == call(api, stranger, str(uuid.uuid4())).json()
    assert ok(track(api, owner, order_id))["status"] == "PLACED"
    assert order_count(stranger) == 0


@pytest.mark.parametrize("order_id", ["x", "D0001", "%00", "1%27--"])
def test_malformed_order_ids(api, login, order_id):
    headers = login()
    refused(track(api, headers, order_id), "NOT_FOUND")
    refused(cancel(api, headers, order_id), "NOT_FOUND")


@contextmanager
def separate_server():
    """A server in its own process. Stopping it loses everything it kept in memory."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port),
         "--log-level", "warning"],
        cwd=BACKEND,
    )  # fmt: skip
    try:
        with httpx2.Client(base_url=f"http://127.0.0.1:{port}", timeout=15) as client:
            deadline = time.monotonic() + 30
            while True:
                try:
                    if client.get("/health").is_success:
                        break
                except httpx2.TransportError:
                    pass
                assert process.poll() is None and time.monotonic() < deadline, "did not start"
                time.sleep(0.1)
            yield client
    finally:
        process.kill()
        process.wait(timeout=10)


def test_status_survives_a_restart(seeded):
    with separate_server() as before:
        headers = login_headers(before)
        kept, cancelled = (ordered(before, headers)["order_id"] for _ in range(2))
        ok(cancel(before, headers, cancelled))
    make_older(kept, 61)
    with separate_server() as after:
        assert ok(track(after, headers, kept))["status"] == "PREPARING"
        assert ok(track(after, headers, cancelled))["status"] == "CANCELLED"
        refused(cancel(after, headers, kept), "CANNOT_CANCEL")
