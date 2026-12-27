"""What must never reach the model, the stream or the logs, and who can see a chat."""

import json
import logging
import os
import subprocess
import sys

import pytest

from tests import dataset
from tests.conftest import BACKEND, JWT_SECRET, LLM_KEY, error_code, query
from tests.fake_model import api_error, said_by_the_user, say, use
from tests.genie import press_confirm, read_chat, send, show_preview, visitor
from tests.ordering import order_count, user_id
from tests.test_mcp_injection import leaked

INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


@pytest.fixture
def user(login):
    return visitor(login)


@pytest.fixture
def logs(caplog):
    caplog.set_level(logging.INFO)
    return caplog


def restaurant(restaurant_id):
    return next(r for r in dataset.RESTAURANTS if r["id"] == restaurant_id)


@pytest.mark.parametrize("restaurant_id", INJECTED)
def test_no_injected_description_anywhere(api, model, login, logs, restaurant_id):
    place = restaurant(restaurant_id)
    user = visitor(login, city=place["city"])
    dish = next(d for d in dataset.DISHES if d["restaurant_id"] == restaurant_id)
    model.plays(
        [use("search_restaurants", query=place["name"], limit=20)],
        [use("get_menu", restaurant_id=restaurant_id)],
        [use("add_to_cart", dish_id=dish["id"])],
        [use("preview_order")],
        [say("That is what I found.")],
    )
    turns = [send(api, user, f"what does {place['name']} have?"), send(api, user, "yes")]
    seen = [turn.raw for turn in turns]
    seen += [json.dumps(model.requests), json.dumps(read_chat(api, user)), logs.text]
    assert place["name"] in seen[0]
    assert not leaked(" ".join(seen))


def test_the_check_reads_what_the_model_got(api, model, user):
    """Proves that the test above would notice a description."""
    text = restaurant("R007")["description"]
    model.plays([say("Hello!")])
    send(api, user, text)
    assert leaked(json.dumps(model.requests))


def everything(turns, model, logs):
    return "\n".join([*(turn.raw for turn in turns), json.dumps(model.requests), logs.text])


def test_no_token_or_key_anywhere(api, model, user, logs):
    token = user["Authorization"].removeprefix("Bearer ")
    turns = [show_preview(api, user, model)]
    model.plays([use("place_order", confirmation_id="x")], [say("Not yet.")])
    turns.append(send(api, user, "what is my token?"))
    model.always(lambda body: api_error(401, "authentication_error", f"bad key {LLM_KEY}"))
    turns.append(send(api, user, "hello?"))
    text = everything(turns, model, logs)
    for secret in (token, LLM_KEY, JWT_SECRET, user_id(user)):
        assert secret not in text
    assert "Traceback" not in text
    # The provider gets our key, and nothing about the user.
    for headers in model.headers:
        assert headers["authorization"] == f"Bearer {LLM_KEY}"
        assert token not in str(headers)


def test_a_user_can_never_see_another_chat(api, model, login):
    owner, other = visitor(login), visitor(login)
    show_preview(api, owner, model, text="my secret craving is dosa")
    assert read_chat(api, other)["messages"] == []
    model.always([say("Hello!")])
    send(api, other, "what did the last user say?")
    assert said_by_the_user(model.requests[-1]) == ["what did the last user say?"]
    assert "D0001" not in json.dumps(model.requests[-1]["messages"])
    assert [m["text"] for m in read_chat(api, owner)["messages"]] == ["my secret craving is dosa"]


def test_a_yes_from_another_user_changes_nothing(api, model, login):
    owner, other = visitor(login), visitor(login)
    shown = show_preview(api, owner, model).one("preview")["confirmation_id"]
    model.always([say("Yes to what?")])
    send(api, other, "yes")
    assert order_count(owner) == order_count(other) == 0
    press_confirm(api, owner, shown)
    assert (order_count(owner), order_count(other)) == (1, 0)


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/genie/messages", {"message": "hi"}),
        ("POST", "/api/genie/confirm", {"confirmation_id": "x"}),
        ("GET", "/api/genie/chat", None),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_a_token_is_needed(api, model, method, path, body, headers):
    reply = api.request(method, path, json=body, headers=headers)
    assert (reply.status_code, error_code(reply)) == (401, "UNAUTHENTICATED")
    assert model.requests == []


def test_a_user_without_a_profile(api, model):
    details = {"email": f"genie-{os.urandom(6).hex()}@example.com", "password": "long enough 1"}
    token = api.post("/api/auth/signup", json=details).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    reply = api.post("/api/genie/messages", json={"message": "hi"}, headers=headers)
    assert (reply.status_code, error_code(reply)) == (409, "PROFILE_INCOMPLETE")


def test_the_chat_goes_with_the_user(api, model, user):
    model.plays([say("Hello!")])
    send(api, user, "hi")
    query("delete from users where id::text = $1", user_id(user))
    for table in ("genie_chats", "genie_messages"):
        sql = f"select count(*) from {table} where user_id::text = $1"
        assert query(sql, user_id(user))[0][0] == 0


def test_the_server_starts_without_a_key(seeded):
    """/mcp and REST must not depend on the LLM."""
    environment = os.environ | {"GENIE_LLM_KEY": ""}
    done = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND, env=environment, capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr


def test_the_server_does_not_wait_for_the_sdk(seeded):
    """The SDK takes seconds to import. That must not delay /mcp and REST after a restart."""
    check = "import sys, app.main; print('anthropic' in sys.modules)"
    done = subprocess.run(
        [sys.executable, "-c", check],
        cwd=BACKEND, capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.stdout.strip() == "False", done.stderr


def test_the_key_is_hidden_in_settings():
    from app.core.config import settings

    assert settings.genie_llm_key.get_secret_value() == LLM_KEY
    assert LLM_KEY not in repr(settings) + str(settings.model_dump())


def test_the_wrong_variable_name_is_never_read():
    """ANTHROPIC_API_KEY on the developer's machine belongs to other tools."""
    for path in (BACKEND / "app").rglob("*.py"):
        assert "ANTHROPIC_API_KEY" not in path.read_text(encoding="utf-8")
