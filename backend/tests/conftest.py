import datetime as dt
import os
from contextlib import contextmanager
from types import SimpleNamespace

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
from fastapi.testclient import TestClient
from sqlalchemy import JSON, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models
from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.schemas import Extraction
from app.services import calls, embed, identity, ingest, revision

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


@pytest.fixture(autouse=True)
def logged_calls(monkeypatch):
    """The rows that would go to `calls`. A second session would commit the test's transaction."""
    rows = []

    @contextmanager
    def session():
        yield SimpleNamespace(add=rows.append, commit=lambda: None)

    monkeypatch.setattr(calls, "get_sessionmaker", lambda: session)
    monkeypatch.setattr(calls, "submit", lambda write, row: write(row))
    return rows


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Gemini fails at once unless a test fakes it: the agent's speculative first call (D78) must never
    reach Google from a test. Not a transient error, so nothing waits on backoff."""

    class Offline:
        def __getattr__(self, name):
            raise RuntimeError("no network in tests")

    from app.services import llm

    monkeypatch.setattr(llm, "gemini", lambda: SimpleNamespace(models=Offline()))


@pytest.fixture
def client(db):
    def override():
        try:
            yield db
        finally:
            db.rollback()  # what closing a real session does with anything uncommitted

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def scripted_extraction(monkeypatch):
    """Make "the LLM" return the given extraction for a text."""
    outputs = {}

    def fake(raw_text, entry_id=None, version=None):
        sections = {key: [] for key in Extraction.model_fields}
        return Extraction.model_validate({**sections, **outputs.get(raw_text, {})}, context={"raw_text": raw_text})

    monkeypatch.setattr(ingest.extract, "extract", fake)
    monkeypatch.setattr(revision.extract, "extract", fake)
    no_network = SimpleNamespace(embed_document=lambda *args: None, embed_query=lambda *args: [0.0] * 768)
    monkeypatch.setattr(embed, "get_embedder", lambda: no_network)
    return outputs


@pytest.fixture
def capture(client, scripted_extraction):
    """Type an entry whose extraction is given. Leaves it in review."""

    def run(text: str, recorded: str = "2026-11-18T14:00:00", **extraction) -> dict:
        scripted_extraction[text] = extraction
        response = client.post("/entries/text", json={"text": text, "recorded_at": recorded})
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "review", response.json()
        return response.json()

    return run


@pytest.fixture
def commit(client):
    def run(entry: dict, expect: int = 200, **body) -> dict:
        response = client.post(f"/entries/{entry['id']}/commit", json=body)
        assert response.status_code == expect, response.text
        return response.json()

    return run
