import datetime as dt
import os

# Set before the app is imported, so tests can never reach the real database or providers in .env.
os.environ.update(
    DATABASE_URL="sqlite://",
    GEMINI_API_KEY="test-not-a-key",
    GROQ_API_KEY="test-not-a-key",
    GOOGLE_SERVICE_ACCOUNT_JSON="tests/no-such-file",
    GOOGLE_CALENDAR_ID="test-calendar",
    DEMO_USER_ID="00000000-0000-4000-8000-000000000001",
    APP_TIMEZONE="Asia/Karachi",
    FRONTEND_ORIGIN="https://recall.example",
)

import pytest
from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models
from app.config import get_settings
from app.db import Base
from app.services import identity

# In-memory SQLite is enough for the SQL tools. Teach it the Postgres-only column types.
models.UserAnchor.__table__.c.aliases.type = JSON()


@compiles(Vector, "sqlite")
@compiles(TSVECTOR, "sqlite")
@compiles(JSONB, "sqlite")
def _as_text(element, compiler, **kw):
    return "TEXT"


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def on_connect(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.create_function("to_tsvector", 2, lambda config, text: text, deterministic=True)

    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        session.add(models.User(id=get_settings().demo_user_id, name="Test"))
        session.commit()
        yield session
    engine.dispose()


@pytest.fixture
def user_id():
    return get_settings().demo_user_id


@pytest.fixture
def make_entry(db, user_id):
    def make(raw_text: str, recorded: str = "2026-11-18T10:00:00", status: str = "committed") -> models.Entry:
        entry = models.Entry(
            user_id=user_id,
            kind="text",
            raw_text=raw_text,
            recorded_at=dt.datetime.fromisoformat(recorded),
            status=status,
        )
        db.add(entry)
        db.commit()
        return entry

    return make


@pytest.fixture
def make_person(db, user_id):
    def make(name: str, disambiguator=None, relation=None, source="extraction", notes=None) -> models.Person:
        person = models.Person(
            user_id=user_id, display_name=name, disambiguator=disambiguator, relation=relation, notes=notes
        )
        person.aliases.append(
            models.PersonAlias(user_id=user_id, alias_normalised=identity.normalise_alias(name), source=source)
        )
        db.add(person)
        db.commit()
        return person

    return make
