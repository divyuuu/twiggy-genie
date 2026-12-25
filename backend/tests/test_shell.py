import asyncio
import http.client
import json

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.core.config import Settings
from app.core.db import engine_options
from tests.conftest import JWT_SECRET, PUBLIC_HOST

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
ACCEPT = {"Accept": "application/json, text/event-stream"}


def post_mcp(base_url, headers):
    return httpx2.post(
        f"{base_url}/mcp", json=INITIALIZE, headers=ACCEPT | headers, follow_redirects=False
    )


def test_health_queries_the_database(base_url):
    response = httpx2.get(f"{base_url}/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_reports_a_dead_database_without_leaking_details(base_url, monkeypatch):
    from sqlalchemy.ext.asyncio import create_async_engine

    dead = create_async_engine("postgresql+asyncpg://user:hunter2@127.0.0.1:1/none")
    monkeypatch.setattr("app.main.engine", dead)
    response = httpx2.get(f"{base_url}/health", timeout=15)
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unreachable"}


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        "Bearer wrong",
        "Bearer",
        "Basic {token}",
        "Bearer t\u00f6ken".encode("latin-1"),
    ],
    ids=["missing", "wrong", "empty", "not-bearer", "non-ascii"],
)
def test_mcp_rejects_bad_tokens(base_url, login, authorization):
    if authorization == "Basic {token}":  # A real token, sent the wrong way.
        authorization = login()["Authorization"].replace("Bearer", "Basic")
    headers = {} if authorization is None else {"Authorization": authorization}
    assert post_mcp(base_url, headers).status_code == 401


def test_mcp_rejects_an_empty_token_with_trailing_space(base_url):
    # httpx2 refuses to send this header, so use the standard library client.
    connection = http.client.HTTPConnection(base_url.removeprefix("http://"), timeout=10)
    headers = ACCEPT | {"Authorization": "Bearer ", "Content-Type": "application/json"}
    connection.request("POST", "/mcp", json.dumps(INITIALIZE), headers)
    assert connection.getresponse().status == 401
    connection.close()


def test_mcp_path_is_served_without_a_redirect(base_url, login):
    assert post_mcp(base_url, login()).status_code == 200


def test_mcp_accepts_the_deployed_hostname(base_url, login):
    assert post_mcp(base_url, login() | {"Host": PUBLIC_HOST}).status_code == 200


def test_mcp_rejects_an_unknown_hostname(base_url, login):
    assert post_mcp(base_url, login() | {"Host": "evil.example"}).status_code == 421


def test_real_client_lists_and_calls_a_tool(base_url, login):
    headers = login()

    async def run():
        async with httpx2.AsyncClient(headers=headers) as http:
            transport = streamable_http_client(f"{base_url}/mcp", http_client=http)
            async with Client(transport) as client:
                tools = (await client.list_tools()).tools
                result = await client.call_tool("view_cart", {})
                return [t.name for t in tools], result

    names, result = asyncio.run(run())
    assert "view_cart" in names and "ping" not in names
    assert not result.is_error
    assert result.structured_content["items"] == []


def test_supabase_url_gets_async_driver_and_tls():
    url, options = engine_options(
        "postgresql://postgres.ref:p%40ss@aws-0-x.pooler.supabase.com:5432/postgres?sslmode=require"
    )
    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "p@ss"
    assert "sslmode" not in url.query
    assert options["ssl"] == "require"


def test_startup_needs_no_shared_token(monkeypatch):
    monkeypatch.delenv("MCP_DEV_TOKEN", raising=False)
    settings = Settings(database_url="postgresql://x", jwt_secret=JWT_SECRET, _env_file=None)
    assert "mcp_dev_token" not in settings.model_dump()


def test_short_jwt_secret_is_refused_at_startup():
    with pytest.raises(ValueError, match="jwt_secret"):
        Settings(database_url="postgresql://x", jwt_secret="short", _env_file=None)
