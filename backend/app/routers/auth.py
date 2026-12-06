"""Accounts (D89): sign up, sign in, the current user and their notification settings."""

import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import DB, UserId
from app.models import User, UserAnchor
from app.services import audit, auth

router = APIRouter(prefix="/auth", tags=["auth"])

DEFAULT_ANCHORS = [
    {"name": "Eid", "aliases": ["eid"], "date": None},
    {"name": "exams end", "aliases": ["exams", "finals", "end of exams"], "date": None},
    {"name": "mids", "aliases": ["midterms", "mid terms", "mid exams"], "date": None},
    {"name": "semester start", "aliases": ["new semester", "start of semester", "semester starts"], "date": None},
]
ATTEMPTS_PER_MINUTE = 10
_attempts: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


class SignUpIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(max_length=254)
    password: str = Field(min_length=auth.MIN_PASSWORD, max_length=200)


class SignInIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class UserSettings(BaseModel):
    reflection_email: bool = False
    reminder_email: bool = False


class MeOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None
    settings: UserSettings
    auth_enabled: bool
    mail_enabled: bool


class SessionOut(BaseModel):
    token: str
    user: MeOut


def _throttle(request: Request, email: str) -> None:
    """A small brute-force brake per address and client: 10 tries a minute."""
    key = f"{email}|{request.client.host if request.client else '?'}"
    now = time.monotonic()
    with _lock:
        window = _attempts[key]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= ATTEMPTS_PER_MINUTE:
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
        window.append(now)


def _me(user: User) -> MeOut:
    settings = get_settings()
    return MeOut(
        id=user.id,
        name=user.name,
        email=user.email,
        settings=UserSettings(**{k: v for k, v in (user.settings or {}).items() if k in UserSettings.model_fields}),
        auth_enabled=settings.auth_enabled,
        mail_enabled=settings.mail_enabled,
    )


@router.post("/signup", response_model=SessionOut, status_code=201)
def sign_up(db: DB, request: Request, body: SignUpIn):
    if not get_settings().auth_enabled:
        raise HTTPException(409, "Sign-up is off: this server runs without accounts")
    if not get_settings().allow_signup:
        raise HTTPException(403, "Sign-up is closed")
    email = auth.normalise_email(body.email)
    _throttle(request, email)
    if not auth.valid_email(email):
        raise HTTPException(422, "Enter a valid email address")
    if db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(id=uuid.uuid4(), name=body.name.strip(), email=email, password_hash=auth.hash_password(body.password))
    db.add(user)
    db.flush()
    db.add_all(UserAnchor(user_id=user.id, **anchor) for anchor in DEFAULT_ANCHORS)
    audit.record(db, user.id, "user", "account.created", "user", None)
    db.commit()
    return SessionOut(token=auth.make_token(user.id), user=_me(user))


@router.post("/login", response_model=SessionOut)
def sign_in(db: DB, request: Request, body: SignInIn):
    if not get_settings().auth_enabled:
        raise HTTPException(409, "Sign-in is off: this server runs without accounts")
    email = auth.normalise_email(body.email)
    _throttle(request, email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not auth.check_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return SessionOut(token=auth.make_token(user.id), user=_me(user))


@router.get("/me", response_model=MeOut)
def me(db: DB, user_id: UserId):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "No such user")
    return _me(user)


@router.put("/me/settings", response_model=MeOut)
def update_settings(db: DB, user_id: UserId, body: UserSettings):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "No such user")
    user.settings = {**(user.settings or {}), **body.model_dump()}
    db.commit()
    return _me(user)
