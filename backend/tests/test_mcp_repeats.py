"""Every cart, order, search and menu test again, with each step sent to its MCP tool.

These are the same test functions the REST suite runs. Only the "api" fixture differs, so the two
ways in cannot drift apart, and a new REST test is repeated here without being copied.
"""

import pytest

from tests import (
    test_cart,
    test_chat_allergens,
    test_confirmation,
    test_limits,
    test_menu,
    test_orders,
    test_search,
)
from tests.mcp_api import McpApi

# Tests that cannot run through a tool, and where the same thing is checked instead.
NOT_REPEATED = {
    "test_cart_and_orders_need_a_token": "expects HTTP 401: see test_mcp.py",
    "test_the_new_tables_exist_with_row_level_security": "reads only the database",
    "test_no_mcp_tool_can_clear_an_allergen": "already uses MCP",
    "test_only_the_rest_route_uses_the_clearing_code": "reads only the source code",
    "test_status_survives_a_restart": "starts its own servers: see test_mcp.py",
    "test_unknown_allergen_is_refused_not_ignored": "sends a list as text: see test_mcp.py",
}

found = set()
for module in (
    test_cart,
    test_chat_allergens,
    test_confirmation,
    test_limits,
    test_menu,
    test_orders,
    test_search,
):
    for name, function in vars(module).items():
        if name.startswith("test_") and callable(function):
            assert name not in found, f"two modules have {name}, so one would be lost"
            found.add(name)
            if name not in NOT_REPEATED:
                globals()[name] = function
assert set(NOT_REPEATED) <= found, "a listed test no longer exists"
del name, function


@pytest.fixture
def api(api):
    return McpApi(api)
