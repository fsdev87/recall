"""Request dependencies shared by every router."""

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.services import auth


def _token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    # <audio> and <img> cannot send headers, so file routes also accept ?token= (D89).
    return request.query_params.get("token")


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> uuid.UUID:
    """The signed-in user. With no AUTH_SECRET (tests, evaluation, local runs) it is the demo user."""
    settings = get_settings()
    if not settings.auth_enabled:
        return settings.demo_user_id
    token = _token(request)
    if not token:
        raise HTTPException(401, "Sign in first", headers={"WWW-Authenticate": "Bearer"})
    try:
        user_id = auth.read_token(token)
    except auth.BadToken:
        raise HTTPException(401, "Your session has expired. Sign in again.", headers={"WWW-Authenticate": "Bearer"})
    if db.scalar(select(User.id).where(User.id == user_id)) is None:
        raise HTTPException(401, "This account no longer exists", headers={"WWW-Authenticate": "Bearer"})
    return user_id


DB = Annotated[Session, Depends(get_db)]
UserId = Annotated[uuid.UUID, Depends(current_user)]
