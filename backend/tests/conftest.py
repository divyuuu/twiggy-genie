"""Runs the real app on a real port, so tests cover HTTP, auth and lifespan.

Needs a local Postgres database: set TEST_DATABASE_URL. The tests create tables and users.
"""

import asyncio
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import asyncpg
import httpx2
import pytest
import uvicorn

from tests.fake_model import FakeModel

BACKEND = Path(__file__).resolve().parents[1]
JWT_SECRET = "test-jwt-secret-that-is-at-least-32-characters"
PUBLIC_HOST = "genie-test.onrender.com"
LLM_KEY = "not-a-real-llm-key"
FRONTEND = "https://genie-test.vercel.app"
DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/postgres")

if urlsplit(DATABASE_URL).hostname not in ("localhost", "127.0.0.1"):
    raise RuntimeError("TEST_DATABASE_URL must be a local database: the tests write to it")

os.environ["DATABASE_URL"] = DATABASE_URL
os.environ["JWT_SECRET"] = JWT_SECRET
os.environ["RENDER_EXTERNAL_HOSTNAME"] = PUBLIC_HOST
os.environ["GENIE_LLM_KEY"] = LLM_KEY
os.environ["ALLOWED_ORIGINS"] = FRONTEND


def run_module(*args):
    result = subprocess.run(
        [sys.executable, "-m", *args], cwd=BACKEND, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def query(sql, *args):
    """Read or change the test database directly, without going through the app."""

    async def run():
        connection = await asyncpg.connect(DATABASE_URL)
        try:
            return await connection.fetch(sql, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


@pytest.fixture(scope="session")
def seeded():
    run_module("alembic", "upgrade", "head")
    run_module("app.seed")


@pytest.fixture(scope="session")
def base_url(seeded):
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


@pytest.fixture
def api(base_url):
    with httpx2.Client(base_url=base_url, timeout=15) as client:
        yield client


@pytest.fixture
def login(api):
    """login(diet="veg", ...) creates a test user and returns its auth headers."""

    def create(**profile):
        response = api.post("/api/eval/token", json={"diet": "nonveg", "allergens": []} | profile)
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}

    return create


@pytest.fixture(autouse=True)
def geocoder(monkeypatch):
    """No test may reach the real Nominatim. Tests set .reply and read .requests."""
    from app.services import geocoding

    class FakeNominatim:
        reply = staticmethod(lambda request: httpx2.Response(200, json=[]))

        def __init__(self):
            self.requests = []

        def handle(self, request):
            self.requests.append(request)
            return self.reply(request)

    fake = FakeNominatim()
    monkeypatch.setattr(geocoding, "transport", httpx2.MockTransport(fake.handle))
    monkeypatch.setattr(geocoding, "MIN_INTERVAL_SECONDS", 0)
    geocoding.cache.clear()
    return fake


@pytest.fixture(autouse=True)
def model(monkeypatch):
    """No test may reach the real Claude API. Tests script the replies and read .requests."""
    from app.agent import llm

    fake = FakeModel()
    monkeypatch.setattr(llm, "transport", httpx2.MockTransport(fake.handle))
    yield fake
    # The app catches every error from the model, so report ours here.
    assert not fake.problems, fake.problems


def error_code(response):
    return response.json()["error"]["code"]
