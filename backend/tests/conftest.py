"""Runs the real app on a real port, so tests cover HTTP, auth and lifespan.

Needs a Postgres database: set TEST_DATABASE_URL (never point it at production).
"""

import os
import threading
import time

import pytest
import uvicorn

TOKEN = "test-token-that-is-at-least-32-characters"
PUBLIC_HOST = "genie-test.onrender.com"

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/postgres"
)
os.environ["MCP_DEV_TOKEN"] = TOKEN
os.environ["RENDER_EXTERNAL_HOSTNAME"] = PUBLIC_HOST


@pytest.fixture(scope="session")
def base_url():
    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            pytest.fail("server did not start")
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)
