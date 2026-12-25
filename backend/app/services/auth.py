import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.models import User

ALGORITHM = "HS256"
# OWASP's Argon2id settings: 19 MiB a hash, which suits a small server.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
# Checked when the email is unknown, so both kinds of failed login take the same time.
_DUMMY_HASH = _hasher.hash("no user has this password")


def create_token(user_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    expires = now + timedelta(days=settings.token_lifetime_days)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": expires}, settings.jwt_secret, ALGORITHM
    )


async def user_from_token(session: AsyncSession, token: str) -> User:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "iat", "exp"]},
        )
        user = await session.get(User, uuid.UUID(claims["sub"]))
    except (jwt.PyJWTError, ValueError):
        user = None
    if user is None:
        raise AppError("UNAUTHENTICATED", "Missing, invalid or expired token.", "Log in again.")
    return user


async def sign_up(session: AsyncSession, email: str, password: str) -> str:
    # Hashing is slow on purpose. A thread keeps the server responsive meanwhile.
    password_hash = await asyncio.to_thread(_hasher.hash, password)
    user = User(email=email.lower(), password_hash=password_hash)
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        raise AppError("EMAIL_TAKEN", "This email already has an account.", "Log in.") from None
    return create_token(user.id)


async def log_in(session: AsyncSession, email: str, password: str) -> str:
    user = await session.scalar(select(User).where(User.email == email.lower()))
    stored = user.password_hash if user and user.password_hash else _DUMMY_HASH
    try:
        await asyncio.to_thread(_hasher.verify, stored, password)
    except (VerificationError, InvalidHashError):
        user = None
    if user is None:
        raise AppError("INVALID_CREDENTIALS", "Wrong email or password.")
    return create_token(user.id)
