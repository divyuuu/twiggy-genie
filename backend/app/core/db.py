from collections.abc import AsyncIterator

from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


def engine_options(database_url: str) -> tuple[URL, dict]:
    """Turn the string Supabase shows into what asyncpg needs.

    Supabase gives "postgresql://...", sometimes with "?sslmode=require". asyncpg needs its
    own driver name and takes TLS as a connect argument instead of a query parameter.
    """
    url = make_url(database_url).set(drivername="postgresql+asyncpg")
    url = url.difference_update_query(["sslmode"])
    is_local = url.host in ("localhost", "127.0.0.1")
    return url, {"ssl": "disable" if is_local else "require", "timeout": 4}


_url, _connect_args = engine_options(settings.database_url)
# A small pool: Supabase Free allows few connections through the session pooler.
engine = create_async_engine(
    _url, connect_args=_connect_args, pool_size=5, max_overflow=0, pool_pre_ping=True
)
new_session = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with new_session() as session:
        yield session
