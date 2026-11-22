from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    options = {}
    if url.startswith("postgresql+psycopg"):
        options = {
            # Supabase's transaction pooler cannot keep prepared statements.
            "connect_args": {"prepare_threshold": None, "connect_timeout": 10},
            # The session pooler allows 15 clients in total, shared with scripts and local servers.
            "pool_size": 4,
            "max_overflow": 3,
            "pool_recycle": 600,
        }
    # hide_parameters: error messages would otherwise quote the user's own entries into the logs.
    return create_engine(url, pool_pre_ping=True, hide_parameters=True, **options)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with get_sessionmaker()() as session:
        yield session
