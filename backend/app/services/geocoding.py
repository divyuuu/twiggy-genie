"""Address lookup with OpenStreetMap's Nominatim.

Usage policy: https://operations.osmfoundation.org/policies/nominatim/
Identify the app, at most one request a second, cache results, send no personal data.
"""

import asyncio
import logging
import time

import httpx2

from app.core.config import settings
from app.services.eta import Point

logger = logging.getLogger(__name__)
# The HTTP client logs every URL at INFO, and ours contain the user's area and PIN code.
logging.getLogger("httpx2").setLevel(logging.WARNING)

MIN_INTERVAL_SECONDS = 1.1
# Covers waiting in the queue too. A slow lookup must not hold up saving a profile.
TOTAL_TIMEOUT_SECONDS = 8
CACHE_SIZE = 1000

transport: httpx2.AsyncBaseTransport | None = None  # Tests replace this.
cache: dict[str, Point | None] = {}
_lock = asyncio.Lock()
_last_request = 0.0


async def geocode(area: str, city: str, pincode: str) -> Point | None:
    """Find an area. None means "not found" or "unavailable"; the caller falls back.

    The street address is deliberately not a parameter, so it never leaves our server.
    """
    if not settings.nominatim_url:
        return None
    query = f"{area}, {city}, {pincode}"
    try:
        # One request at a time. The lock also makes repeats wait and then use the cache.
        async with asyncio.timeout(TOTAL_TIMEOUT_SECONDS), _lock:
            if query not in cache:
                point = await _request(query)
                if len(cache) >= CACHE_SIZE:
                    cache.clear()
                cache[query] = point
            return cache[query]
    except (httpx2.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as error:
        # Log only the type: the message can contain the address.
        logger.warning("geocoding failed: %s", type(error).__name__)
        return None


async def _request(query: str) -> Point | None:
    global _last_request
    await asyncio.sleep(max(0, _last_request + MIN_INTERVAL_SECONDS - time.monotonic()))
    _last_request = time.monotonic()
    async with httpx2.AsyncClient(
        transport=transport, headers={"User-Agent": settings.nominatim_user_agent}
    ) as client:
        response = await client.get(
            settings.nominatim_url,
            params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
        )
    response.raise_for_status()
    results = response.json()
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])
