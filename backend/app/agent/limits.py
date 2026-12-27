"""How often a user may write, and how much Genie may spend in a day.

The counters are in the database, so a restart does not reset them.
"""

import hashlib
import hmac
import ipaddress
import uuid
from datetime import UTC, datetime, timedelta
from math import ceil

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import new_session
from app.core.errors import AppError
from app.models import GenieUsage

MINUTE, DAY = timedelta(minutes=1), timedelta(days=1)
SPEND = "spend"
KEEP_COUNTERS = 2 * DAY


def now() -> datetime:
    return datetime.now(UTC)


def _start(moment: datetime, window: timedelta) -> datetime:
    day = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return day if window == DAY else moment.replace(second=0, microsecond=0)


async def count_message(session: AsyncSession, user_id: uuid.UUID, address: str) -> None:
    """Count this message for the user and the address, or refuse it.

    The caller commits. A refusal rolls back, so refused messages do not use up the day.
    """
    moment = now()
    user, place = f"user:{user_id}", f"ip:{_scrambled(address)}"
    # Always in this order. Another order could make two requests wait for each other.
    for name, window, limit in (
        (f"{user}:minute", MINUTE, settings.genie_user_messages_per_minute),
        (f"{user}:day", DAY, settings.genie_user_messages_per_day),
        (f"{place}:minute", MINUTE, settings.genie_ip_messages_per_minute),
        (f"{place}:day", DAY, settings.genie_ip_messages_per_day),
    ):
        start = _start(moment, window)
        if await _add(session, name, start, 1, limit) is None:
            seconds = ceil((start + window - moment).total_seconds())
            raise AppError(
                "RATE_LIMITED",
                f"Too many messages. Please try again in {_duration(seconds)}.",
                "The Confirm button of a preview on the screen still works.",
                retry_after_seconds=seconds,
            )
    await session.execute(
        delete(GenieUsage).where(
            GenieUsage.starts_at < moment - KEEP_COUNTERS, GenieUsage.name != SPEND
        )
    )


async def book_spend(cost: int) -> datetime | None:
    """Set aside the highest possible cost of a call, in millionths of a dollar.

    Booking first means that many calls at once cannot pass the cap together. Returns the day it
    was booked on, or None if it does not fit any more.
    """
    day = _start(now(), DAY)
    async with new_session() as session:
        cap = int(settings.genie_daily_spend_usd * 1_000_000)
        total = await _add(session, SPEND, day, cost, cap)
        await session.commit()
    return None if total is None else day


async def correct_spend(day: datetime, difference: int) -> None:
    """Replace a booked cost with the real one."""
    async with new_session() as session:
        await session.execute(
            update(GenieUsage)
            .where(GenieUsage.name == SPEND, GenieUsage.starts_at == day)
            .values(used=GenieUsage.used + difference)
        )
        await session.commit()


async def _add(
    session: AsyncSession, name: str, starts_at: datetime, amount: int, limit: int
) -> int | None:
    """Add to a counter unless that would pass the limit. One statement, so nothing can race it."""
    if amount > limit:
        return None
    new_row = insert(GenieUsage).values(name=name, starts_at=starts_at, used=amount)
    return await session.scalar(
        new_row.on_conflict_do_update(
            index_elements=[GenieUsage.name, GenieUsage.starts_at],
            set_={"used": GenieUsage.used + amount},
            where=GenieUsage.used + amount <= limit,
        ).returning(GenieUsage.used)
    )


def _scrambled(address: str) -> str:
    """A code for this address. We can count with it, and nobody can read the address from it."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        ip = None
    if ip and ip.version == 6:
        # One home or phone gets a whole /64 network, so count that as one address.
        address = str(ipaddress.ip_network((ip, 64), strict=False))
    key = settings.jwt_secret.encode()
    return hmac.new(key, f"genie-ip:{address}".encode(), hashlib.sha256).hexdigest()[:32]


def _duration(seconds: int) -> str:
    if seconds < 120:
        return f"{seconds} seconds"
    minutes = ceil(seconds / 60)
    return f"{minutes} minutes" if minutes < 120 else f"{ceil(minutes / 60)} hours"
