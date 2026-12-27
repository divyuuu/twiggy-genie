import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.agent.llm import load_sdk
from app.api import auth, cart, genie, orders, profile, restaurants
from app.api.cors import RestCors
from app.api.errors import add_error_handlers
from app.core.config import settings
from app.core.db import engine
from app.mcp.server import mcp, mcp_app

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # A mounted app's own lifespan never runs, so the MCP session manager starts here.
    async with mcp.session_manager.run():
        # Runs next to the first requests, which do not wait for it.
        warm_up = asyncio.create_task(load_sdk())
        yield
        await warm_up
    await engine.dispose()


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
add_error_handlers(app)
app.add_middleware(
    RestCors,
    allow_origins=settings.origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization"],
)
app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(restaurants.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(genie.router)


@app.get("/health")
async def health() -> JSONResponse:
    """Runs a real query, so it fails when the database is down.

    Render allows a health check five seconds, so give up just before that.
    """
    try:
        async with asyncio.timeout(4.5), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as error:
        # Log only the type: driver messages can contain connection details.
        logger.error("health check failed: %s", type(error).__name__)
        return JSONResponse({"status": "error", "database": "unreachable"}, status_code=503)
    return JSONResponse({"status": "ok", "database": "ok"})


# Must stay last: a mount at "/" matches every path. Mounting at "/mcp" instead would
# redirect to "/mcp/", and some clients drop the bearer token on a redirect.
app.mount("/", mcp_app)
