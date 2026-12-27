"""Which websites may call us from a browser: only the exact ones in ALLOWED_ORIGINS."""

import httpx2
import pytest

from app.core.config import Settings, settings
from tests.conftest import FRONTEND, JWT_SECRET, error_code
from tests.fake_model import say
from tests.genie import post_message, press_confirm, show_preview, visitor
from tests.test_shell import ACCEPT, INITIALIZE

ALLOW_ORIGIN = "access-control-allow-origin"
OTHER_SITES = [
    "https://evil.example",
    "https://other-project.vercel.app",
    "https://genie-test-git-main-someone.vercel.app",
    f"{FRONTEND}.evil.example",
    FRONTEND.replace("https://", "https://www."),
    FRONTEND.replace("https:", "http:"),
    f"{FRONTEND}:8443",
    "null",
]
# Every call the frontend makes.
CALLS = [
    ("GET", "/health"),
    ("POST", "/api/auth/signup"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/eval/token"),
    ("GET", "/api/profile"),
    ("PUT", "/api/profile"),
    ("GET", "/api/cart"),
    ("DELETE", "/api/cart/allergens/dairy"),
    ("GET", "/api/orders/some-id"),
    ("POST", "/api/orders/some-id/cancel"),
    ("GET", "/api/genie/chat"),
    ("POST", "/api/genie/messages"),
    ("POST", "/api/genie/confirm"),
]


def ask_first(api, method, path, origin=FRONTEND, headers="authorization,content-type"):
    """The preflight request that a browser sends before the real one."""
    return api.options(
        path,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        },
    )


@pytest.mark.parametrize(("method", "path"), CALLS)
def test_our_site_may_make_every_call(api, method, path):
    response = ask_first(api, method, path)
    assert response.status_code == 200
    assert response.headers[ALLOW_ORIGIN] == FRONTEND
    assert method in response.headers["access-control-allow-methods"].split(", ")
    allowed = response.headers["access-control-allow-headers"].lower().split(", ")
    assert {"authorization", "content-type"} <= set(allowed)


@pytest.mark.parametrize("origin", OTHER_SITES)
def test_another_site_is_refused(api, login, origin):
    before = ask_first(api, "POST", "/api/genie/messages", origin)
    assert before.status_code == 400
    assert ALLOW_ORIGIN not in before.headers
    # Even with a real token, the browser does not let that site read the answer.
    response = api.get("/api/profile", headers=login() | {"Origin": origin})
    assert ALLOW_ORIGIN not in response.headers


def test_no_answer_allows_every_site_or_cookies(api, login):
    for response in (
        ask_first(api, "GET", "/api/profile"),
        api.get("/api/profile", headers=login() | {"Origin": FRONTEND}),
    ):
        assert response.headers[ALLOW_ORIGIN] == FRONTEND
        assert "access-control-allow-credentials" not in response.headers
        # Otherwise a cache could give one site the answer meant for another.
        assert "Origin" in response.headers["vary"]


def test_errors_can_be_read_by_our_site(api, model, login, monkeypatch):
    ours = {"Origin": FRONTEND}
    user = visitor(login) | ours

    def check(response, status, code):
        assert (response.status_code, error_code(response)) == (status, code)
        assert response.headers[ALLOW_ORIGIN] == FRONTEND

    check(api.get("/api/cart", headers=ours), 401, "UNAUTHENTICATED")
    check(api.get("/api/orders/none", headers=user), 404, "NOT_FOUND")
    check(api.post("/api/genie/messages", json={}, headers=user), 422, "INVALID_INPUT")
    stale = {"confirmation_id": "old", "approve": []}
    check(api.post("/api/genie/confirm", json=stale, headers=user), 409, "CONFIRMATION_INVALID")
    monkeypatch.setattr(settings, "genie_user_messages_per_minute", 0)
    check(post_message(api, user, "hi"), 429, "RATE_LIMITED")


def test_the_event_stream_can_be_read_by_our_site(api, model, login):
    user = visitor(login) | {"Origin": FRONTEND}
    model.plays([say("Hello!")])
    response = post_message(api, user, "hi")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers[ALLOW_ORIGIN] == FRONTEND
    # The headers that keep a proxy from holding the stream back are still there.
    assert response.headers["x-accel-buffering"] == "no"


def test_a_whole_order_works_with_an_origin(api, model, login):
    user = visitor(login) | {"Origin": FRONTEND}
    shown = show_preview(api, user, model).one("preview")
    turn = press_confirm(api, user, shown["confirmation_id"])
    assert turn.one("order")["status"] == "PLACED"


@pytest.mark.parametrize("origin", [FRONTEND, "https://evil.example"])
def test_mcp_answers_exactly_as_before(base_url, login, origin):
    """No web page may call /mcp, not even ours. Assistants send no Origin."""
    url, page, token = f"{base_url}/mcp", {"Origin": origin}, login()
    before = {"Access-Control-Request-Method": "POST"}
    answers = [
        httpx2.options(url, headers=page | before),
        httpx2.post(url, json=INITIALIZE, headers=page | ACCEPT),
        httpx2.post(url, json=INITIALIZE, headers=page | ACCEPT | token),
    ]
    assert [answer.status_code for answer in answers] == [401, 401, 403]
    for answer in answers:
        assert "vary" not in answer.headers
        assert not [name for name in answer.headers if name.startswith("access-control")]
    assert httpx2.post(url, json=INITIALIZE, headers=ACCEPT | token).status_code == 200


def configured(value):
    return Settings(
        database_url="postgresql://x", jwt_secret=JWT_SECRET, allowed_origins=value, _env_file=None
    )


def test_no_site_is_allowed_by_default(monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS")
    empty = Settings(database_url="postgresql://x", jwt_secret=JWT_SECRET, _env_file=None)
    assert empty.origins == []


def test_origins_are_read_from_the_setting():
    value = " https://a.vercel.app/ ,http://localhost:3000,, "
    # An address copied from the browser ends with a slash. An origin never does.
    assert configured(value).origins == ["https://a.vercel.app", "http://localhost:3000"]


@pytest.mark.parametrize(
    "value",
    [
        "*",
        "https://*.vercel.app",
        "https://ok.vercel.app,*",
        "a.vercel.app",
        "https://a.vercel.app/genie",
        "https://a.vercel.app https://b.vercel.app",
        "http://a.vercel.app",
        "null",
    ],
)
def test_anything_but_exact_addresses_stops_the_start(value):
    with pytest.raises(ValueError, match="allowed_origins"):
        configured(value)
