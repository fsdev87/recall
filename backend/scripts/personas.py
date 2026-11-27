"""Throwaway users for verification and evaluation.

A persona's id is derived from its name in a private namespace, and its row is marked with a prefix.
Deleting checks both, so this can never remove the demo user or anybody else's data.
"""

import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, text, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import Person, User, UserAnchor

NAMESPACE = uuid.UUID("6f1c8f0e-2d55-4a4e-9a57-3d1c2b7e9a10")
PREFIX = "[test persona] "
DEFAULT_ANCHORS = [
    {"name": "Eid", "aliases": ["eid"], "date": None},
    {"name": "exams end", "aliases": ["exams", "finals", "end of exams"], "date": None},
    {"name": "mids", "aliases": ["midterms", "mid terms", "mid exams"], "date": None},
    {"name": "semester start", "aliases": ["new semester", "start of semester", "semester starts"], "date": None},
]


def persona_id(name: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, name)


def remove(db: Session, name: str) -> bool:
    user_id = persona_id(name)
    if user_id == get_settings().demo_user_id:
        raise RuntimeError("refusing to touch the demo user")
    user = db.get(User, user_id)
    if user is None:
        return False
    if user.name != PREFIX + name:
        raise RuntimeError("that user was not created by this script, refusing to delete it")
    if db.get_bind().dialect.name == "postgresql":
        # A persona with many rows cascades for longer than the server's default statement timeout,
        # which cancelled the deletes on 27 November. This raises it for this one transaction only.
        db.execute(text("SET LOCAL statement_timeout = '300s'"))
    db.execute(update(Person).where(Person.user_id == user_id).values(merged_into_id=None))
    db.execute(delete(User).where(User.id == user_id))  # cascades to that user's rows only
    db.commit()
    db.expire_all()
    return True


def create(db: Session, name: str, anchors: list[dict] | None = None) -> uuid.UUID:
    remove(db, name)
    user_id = persona_id(name)
    db.add(User(id=user_id, name=PREFIX + name))
    db.flush()
    for anchor in DEFAULT_ANCHORS if anchors is None else anchors:
        db.add(UserAnchor(user_id=user_id, **anchor))
    db.commit()
    return user_id


def new_session() -> Session:
    return get_sessionmaker()()


@contextmanager
def client_as(user_id: uuid.UUID):
    """The API, in process, as this user."""
    from fastapi.testclient import TestClient

    from app.deps import current_user
    from app.main import app

    app.dependency_overrides[current_user] = lambda: user_id
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(current_user, None)
