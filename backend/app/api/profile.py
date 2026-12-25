from fastapi import APIRouter

from app.api.deps import CurrentProfile, CurrentUser, Session
from app.models import Profile
from app.services import profiles
from app.services.schemas import ProfileIn, ProfileOut

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
async def read_profile(profile: CurrentProfile) -> Profile:
    return profile


@router.put("", response_model=ProfileOut)
async def save_profile(body: ProfileIn, user: CurrentUser, session: Session) -> Profile:
    return await profiles.save_profile(session, user, body)
