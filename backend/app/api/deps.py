from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.models import Profile, User
from app.services.auth import user_from_token
from app.services.profiles import get_profile

Session = Annotated[AsyncSession, Depends(get_session)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


async def current_user(session: Session, bearer: Bearer) -> User:
    return await user_from_token(session, bearer.credentials if bearer else "")


CurrentUser = Annotated[User, Depends(current_user)]


async def current_profile(session: Session, user: CurrentUser) -> Profile:
    return await get_profile(session, user)


CurrentProfile = Annotated[Profile, Depends(current_profile)]
