"""Request dependencies shared by every router."""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db


def current_user() -> uuid.UUID:
    """A3 has one demo user. Supabase Auth replaces this function in A4."""
    return get_settings().demo_user_id


DB = Annotated[Session, Depends(get_db)]
UserId = Annotated[uuid.UUID, Depends(current_user)]
