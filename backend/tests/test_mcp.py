"""What only MCP has: the tool list, tokens on /mcp, and errors that the SDK would get wrong."""

import asyncio
import re
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx2
import jwt
import pytest

from tests.conftest import JWT_SECRET, query
from tests.mcp_api import McpApi, Reply, call, connect, list_tools
from tests.ordering import (
    add,
    cart,
    dish_where,
    fill_cart,
    ok,
    order_count,
    ordered,
    place,
    preview,
    previewed,
    quantities,
    refused,
    track,
    user_id,
)
from tests.test_orders import make_older, separate_server

INPUTS = {
    "search_restaurants": {
        "query", "cuisine", "veg_only", "max_price", "min_rating", "max_eta_minutes", "min_spice",
        "max_spice", "exclude_allergens", "limit",
    },
    "get_menu": {"restaurant_id"},
    "add_to_cart": {"dish_id", "quantity", "exclude_allergens", "replace_cart"},
    "update_cart_item": {"dish_id", "quantity", "replace_with_dish_id"},
    "view_cart": set(),
    "preview_order": {"max_total"},
    "place_order": {"confirmation_id", "approve_over_budget", "approve_high_value"},
    "track_order": {"order_id"},
    "cancel_order": {"order_id"},
    "past_orders": set(),
}  # fmt: skip
SOME_ID = str(uuid.uuid4())
# Arguments that each tool accepts.
VALID = {
    "search_restaurants": {},
    "get_menu": {"restaurant_id": "R001"},
    "add_to_cart": {"dish_id": "D0001"},
    "update_cart_item": {"dish_id": "D0001", "quantity": 1},
    "view_cart": {},
    "preview_order": {},
    "place_order": {"confirmation_id": SOME_ID},
    "track_order": {"order_id": SOME_ID},
    "cancel_order": {"order_id": SOME_ID},
    "past_orders": {},
}
PEANUT = dish_where(lambda d: "peanut" in d["allergens"])["id"]


@pytest.fixture
def api(api):
    return McpApi(api)


@pytest.fixture
def tools(base_url, login):
    return list_tools(base_url, login())


# The tool list


def test_exactly_the_ten_tools_with_exactly_these_inputs(tools):
    inputs = {name: set(tool.input_schema.get("properties", {})) for name, tool in tools.items()}
    assert inputs == INPUTS


def test_every_tool_has_a_strict_input_schema_and_a_typed_output(tools):
    for name, tool in tools.items():
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema["additionalProperties"] is False, name
        assert tool.output_schema["type"] == "object"
        assert tool.output_schema["properties"], name
        assert tool.description


def test_the_schemas_show_the_limits(tools):
    quantity = tools["add_to_cart"].input_schema["properties"]["quantity"]
    assert (quantity["minimum"], quantity["maximum"], quantity["default"]) == (1, 50, 1)
    [number, _null] = tools["update_cart_item"].input_schema["properties"]["quantity"]["anyOf"]
    assert (number["minimum"], number["maximum"]) == (0, 50)
    assert tools["add_to_cart"].input_schema["required"] == ["dish_id"]
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]


@pytest.mark.parametrize(
    ("tool", "phrases"),
    [
        ("add_to_cart", ["every allergen the user has mentioned", "exclude_allergens"]),
        ("preview_order", ["always send max_total", "show", "wait for", "clear yes"]),
        ("place_order", ["clear yes", "APPROVAL_REQUIRED", "ask the user again"]),
    ],
)
def test_the_descriptions_tell_clients_how_to_behave(tools, tool, phrases):
    description = " ".join(tools[tool].description.split()).lower()
    for phrase in phrases:
        assert phrase.lower() in description


def test_only_tools_that_change_nothing_are_marked_read_only(tools):
    read_only = {name for name, tool in tools.items() if tool.annotations.read_only_hint}
    # Not search_restaurants: it remembers the allergens it is given.
    assert read_only == {"get_menu", "view_cart", "track_order", "past_orders"}


# A whole order, as new and older clients make it


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_search_add_preview_place_track_cancel(base_url, login, mode):
    headers = login(diet="veg", city="Bengaluru")

    async def run():
        async with connect(base_url, headers, mode) as client:

            async def step(tool, **arguments):
                return ok(Reply(await client.call_tool(tool, arguments)))

            found = await step("search_restaurants", query="dosa")
            dish = found["restaurants"][0]["dishes"][0]
            await step("add_to_cart", dish_id=dish["id"], quantity=2)
            shown = await step("preview_order", max_total=dish["price"] * 2)
            order = await step("place_order", confirmation_id=shown["confirmation_id"])
            tracked = await step("track_order", order_id=order["order_id"])
            cancelled = await step("cancel_order", order_id=order["order_id"])
            return dish, order, tracked, cancelled

    dish, order, tracked, cancelled = asyncio.run(run())
    assert order["total"] == dish["price"] * 2
    assert tracked["status"] == "PLACED"
    assert cancelled["status"] == "CANCELLED"


def test_an_order_survives_a_restart(seeded):
    with separate_server() as before:
        response = before.post("/api/eval/token", json={"diet": "nonveg", "allergens": []})
        headers = {"Authorization": f"Bearer {ok(response)['token']}"}
        order_id = ordered(McpApi(before), headers)["order_id"]
    make_older(order_id, 61)
    with separate_server() as after:
        assert ok(track(McpApi(after), headers, order_id))["status"] == "PREPARING"


# Tokens


def post(base_url, headers, tool="view_cart", arguments=None):
    """A bare tool call without a handshake, as an attacker could send it."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": {} if arguments is None else arguments},
    }
    accept = {"Accept": "application/json, text/event-stream"}
    return httpx2.post(f"{base_url}/mcp", json=body, headers=accept | headers, timeout=15)


def signed(claims, key=JWT_SECRET, algorithm="HS256"):
    now = datetime.now(UTC)
    claims = {"iat": now, "exp": now + timedelta(days=1)} | claims
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm)


BAD_TOKENS = {
    "missing": lambda user: None,
    "wrong": lambda user: "wrong",
    "old-shared-token": lambda user: "test-token-that-is-at-least-32-characters",
    "expired": lambda user: signed({"sub": user, "exp": datetime.now(UTC) - timedelta(seconds=1)}),
    "never-expires": lambda user: signed({"sub": user, "exp": None}),
    "other-key": lambda user: signed({"sub": user}, "another-secret-that-is-32-characters-long"),
    "unsigned": lambda user: signed({"sub": user}, None, "none"),
    "unknown-user": lambda user: signed({"sub": SOME_ID}),
    "not-a-user-id": lambda user: signed({"sub": "D0001"}),
}


@pytest.mark.parametrize("name", BAD_TOKENS)
def test_bad_tokens_reach_no_tool(base_url, login, name):
    user = user_id(login())
    good, bad = signed({"sub": user}), BAD_TOKENS[name](user)
    assert post(base_url, {"Authorization": f"Bearer {good}"}).status_code == 200
    response = post(base_url, {"Authorization": f"Bearer {bad}"} if bad else {})
    assert response.status_code == 401
    assert "result" not in response.json()


def test_the_token_of_a_deleted_user_stops_working(base_url, login):
    headers = login()
    assert post(base_url, headers).status_code == 200
    user = uuid.UUID(user_id(headers))
    query("delete from profiles where user_id = $1", user)
    query("delete from users where id = $1", user)
    assert post(base_url, headers).status_code == 401


def test_rest_and_mcp_share_the_token_and_the_cart(api, login):
    headers = login()
    ok(add(api.rest, headers, "D0001", 2))
    assert quantities(cart(api, headers)) == {"D0001": 2}
    assert cart(api, headers) == cart(api.rest, headers)


@pytest.mark.parametrize("tool", VALID)
def test_a_user_without_a_profile_is_told_to_complete_it(base_url, api, tool):
    account = {"email": f"{uuid.uuid4()}@example.com", "password": "long enough password"}
    token = ok(api.post("/api/auth/signup", json=account))["token"]
    headers = {"Authorization": f"Bearer {token}"}
    refused(call(base_url, headers, tool, **VALID[tool]), "PROFILE_INCOMPLETE")
    assert query("select * from carts where user_id::text = $1", user_id(headers)) == []


# Bad arguments

# Words that would show the caller how the server is built.
INTERNALS = re.compile(
    r"pydantic|sqlalchemy|asyncpg|traceback|validation error|arguments\n|\[type=|site-packages"
    r"|select |insert |relation |UndefinedTable|File \"",
    re.IGNORECASE,
)


def explained(reply, *words):
    """An INVALID_INPUT that names what is wrong and shows nothing internal."""
    error = refused(reply, "INVALID_INPUT")
    for word in words:
        assert word in error["message"]
    assert not INTERNALS.search(reply.everything), reply.text
    # A refused call saves nothing, not even its allergens. So the caller must send it all again.
    assert "every allergen" in error["hint"]


@pytest.mark.parametrize("argument", ["user_id", "address", "exclude_allergen", "note"])
@pytest.mark.parametrize("tool", VALID)
def test_an_unknown_argument_is_an_error_on_every_tool(base_url, login, tool, argument):
    headers = login()
    reply = call(base_url, headers, tool, **VALID[tool], **{argument: ["peanut"]})
    explained(reply, argument)
    assert query("select * from carts where user_id::text = $1", user_id(headers)) == []


@pytest.mark.parametrize(
    ("tool", "arguments", "field"),
    [
        ("add_to_cart", {"dish_id": "D0001", "quantity": 51}, "quantity"),
        ("add_to_cart", {"dish_id": "D0001", "quantity": 0}, "quantity"),
        ("add_to_cart", {"dish_id": "D0001", "exclude_allergens": "peanut"}, "exclude_allergens"),
        ("add_to_cart", {"dish_id": "D0001", "exclude_allergens": None}, "exclude_allergens"),
        ("add_to_cart", {"dish_id": "D0001", "exclude_allergens": [7]}, "exclude_allergens"),
        ("add_to_cart", {"dish_id": "D1", "exclude_allergens": "[" * 99999}, "exclude_allergens"),
        ("add_to_cart", {"dish_id": 1}, "dish_id"),
        ("add_to_cart", {}, "dish_id"),
        ("update_cart_item", {"dish_id": "D0001"}, "quantity"),
        ("update_cart_item", {"dish_id": "D0001", "quantity": 51}, "quantity"),
        ("search_restaurants", {"min_spice": 4, "max_spice": 2}, "min_spice"),
        ("search_restaurants", {"limit": 21}, "limit"),
        ("preview_order", {"max_total": "under 300"}, "max_total"),
        ("place_order", {}, "confirmation_id"),
        ("place_order", {"confirmation_id": SOME_ID, "approve_high_value": "maybe"}, "approve"),
        ("track_order", {}, "order_id"),
        ("get_menu", {"restaurant_id": None}, "restaurant_id"),
    ],
)  # fmt: skip
def test_bad_values_are_explained_in_our_format(base_url, login, tool, arguments, field):
    explained(call(base_url, login(), tool, **arguments), field)


def test_an_error_does_not_repeat_the_value(base_url, login):
    reply = call(base_url, login(), "add_to_cart", dish_id="D0001", quantity="hunter2")
    explained(reply, "quantity")
    assert "hunter2" not in reply.everything


def test_a_list_sent_as_json_text_still_counts(base_url, login):
    """Some clients, such as Claude Desktop, send a list as text."""
    headers = login()
    reply = call(base_url, headers, "add_to_cart", dish_id=PEANUT, exclude_allergens='["peanut"]')
    refused(reply, "ALLERGEN_VIOLATION")
    found = ok(call(base_url, headers, "search_restaurants", exclude_allergens='["milk"]'))
    assert found["excluded_allergens"] == ["dairy", "peanut"]
    explained(
        call(base_url, headers, "add_to_cart", dish_id="D0001", exclude_allergens='["soy"'),
        "exclude_allergens",
    )


@pytest.mark.parametrize("arguments", [["D0001"], "D0001", 7])
def test_arguments_that_are_not_an_object_run_nothing(base_url, login, arguments):
    headers = login()
    response = post(base_url, headers, "add_to_cart", arguments)
    assert response.status_code != 401
    assert '"result"' not in response.text
    assert "error" in response.text
    assert not INTERNALS.search(response.text)
    assert query("select * from carts where user_id::text = $1", user_id(headers)) == []


def test_an_unknown_tool_is_an_error_in_our_format(base_url, login):
    for name in ("ping", "clear_allergen", "Add_To_Cart", ""):
        refused(call(base_url, login(), name), "NOT_FOUND")


# Failures we did not expect


@contextmanager
def broken(table):
    """Hide a table, so that the next query on it fails inside Postgres."""
    query(f"alter table {table} rename to {table}_hidden")
    try:
        yield
    finally:
        query(f"alter table {table}_hidden rename to {table}")


def test_a_crash_in_any_tool_shows_nothing_internal(base_url, login):
    headers = login()
    with broken("profiles"):
        replies = [call(base_url, headers, tool, **arguments) for tool, arguments in VALID.items()]
    assert len(replies) == 10
    for reply in replies:
        # Only place_order can be repeated blindly. A second add_to_cart could add the dish twice.
        assert "Look at the cart or the order first" in refused(reply, "INTERNAL_ERROR")["hint"]
        assert "profiles" not in reply.everything
        assert not INTERNALS.search(reply.everything), reply.text


def test_a_crash_while_placing_leaves_no_order_and_can_be_retried(api, login):
    headers = login()
    confirmation_id = previewed(api, headers)
    with broken("order_items"):
        reply = place(api, headers, confirmation_id)
    refused(reply, "INTERNAL_ERROR")
    assert not INTERNALS.search(reply.everything), reply.text
    assert order_count(headers) == 0
    assert quantities(cart(api, headers)) == {"D0001": 1}
    ok(place(api, headers, confirmation_id))
    assert order_count(headers) == 1


def test_a_crash_while_checking_the_token_lets_nobody_in(base_url, login):
    headers = login()
    with broken("users"):
        response = post(base_url, headers)
    assert response.status_code >= 500
    assert "users" not in response.text
    assert not INTERNALS.search(response.text)


# Expected failures keep all their details


def test_an_allergen_error_names_the_dish_the_allergen_and_the_source(api, login):
    headers = login(allergens=["peanut"])
    error = refused(
        add(api, headers, PEANUT, exclude_allergens=["groundnut"]), "ALLERGEN_VIOLATION"
    )
    assert error["details"]["allergens"] == [
        {"dish_id": PEANUT, "allergen": "peanut", "source": "chat"},
        {"dish_id": PEANUT, "allergen": "peanut", "source": "profile"},
    ]
    assert error["hint"]


def test_errors_are_the_same_as_over_rest(api, login):
    headers = login(budget=100)
    fill_cart(api, headers, 2001)
    confirmation_id = ok(preview(api, headers))["confirmation_id"]
    over_mcp = refused(place(api, headers, confirmation_id), "APPROVAL_REQUIRED")
    assert over_mcp == refused(place(api.rest, headers, confirmation_id), "APPROVAL_REQUIRED")
    assert over_mcp["details"] == {
        "approvals_required": ["over_budget", "high_value"], "total": 2001, "budget": 100,
    }  # fmt: skip
