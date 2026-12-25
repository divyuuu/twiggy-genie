from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import Session
from app.services import auth, profiles
from app.services.schemas import EvalUserIn

router = APIRouter(prefix="/api", tags=["auth"])


class SignUp(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=8, max_length=128)]


class LogIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=128)]


class Token(BaseModel):
    token: str


@router.post("/auth/signup", status_code=201)
async def signup(body: SignUp, session: Session) -> Token:
    return Token(token=await auth.sign_up(session, body.email, body.password))


@router.post("/auth/login")
async def login(body: LogIn, session: Session) -> Token:
    return Token(token=await auth.log_in(session, body.email, body.password))


@router.post("/eval/token")
async def eval_token(body: EvalUserIn, session: Session) -> Token:
    """Create a fresh test user with this profile. Needs no login."""
    return Token(token=await profiles.create_eval_user(session, body))
