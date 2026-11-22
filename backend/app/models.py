import datetime as dt
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Column,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

EMBEDDING_DIM = 768


class Timestamped:
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Fact(Timestamped):
    """Columns shared by every fact: who it belongs to and the words it came from."""

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    source_span: Mapped[str] = mapped_column(Text)


class User(Timestamped, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)


class Entry(Timestamped, Base):
    __tablename__ = "entries"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'done', 'needs_review', 'failed')", name="ck_entries_status"),
        Index("ix_entries_user_recorded", "user_id", "recorded_at"),
        Index("ix_entries_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_entries_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    recorded_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    audio_path: Mapped[str | None] = mapped_column(Text)
    transcript: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    prompt_version: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), deferred=True)
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(transcript, ''))", persisted=True),
        deferred=True,
    )

    # passive_deletes leaves the cascade to Postgres (ON DELETE CASCADE).
    events: Mapped[list["Event"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    places: Mapped[list["Place"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    promises: Mapped[list["Promise"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    wishes: Mapped[list["Wish"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    birthdays: Mapped[list["Birthday"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class Person(Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    canonical_name: Mapped[str] = mapped_column(Text)

    aliases: Mapped[list["PersonAlias"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class PersonAlias(Base):
    __tablename__ = "person_aliases"
    __table_args__ = (UniqueConstraint("user_id", "alias_normalised", name="uq_alias_per_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    alias_normalised: Mapped[str] = mapped_column(Text)


event_people = Table(
    "event_people",
    Base.metadata,
    Column("event_id", ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
    Column("person_id", ForeignKey("people.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Place(Fact, Base):
    __tablename__ = "places"

    name: Mapped[str] = mapped_column(Text)
    recommended_by_person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)

    recommended_by: Mapped[Person | None] = relationship()


class Event(Fact, Base):
    __tablename__ = "events"

    description: Mapped[str] = mapped_column(Text)
    event_date: Mapped[dt.date | None] = mapped_column(Date)
    date_phrase: Mapped[str | None] = mapped_column(Text)
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id", ondelete="SET NULL"))

    place: Mapped[Place | None] = relationship()
    people: Mapped[list[Person]] = relationship(secondary=event_people, passive_deletes=True)


class Promise(Fact, Base):
    __tablename__ = "promises"
    __table_args__ = (CheckConstraint("status IN ('open', 'done')", name="ck_promises_status"),)

    to_person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(Text)
    due_date: Mapped[dt.date | None] = mapped_column(Date)
    date_phrase: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="open", server_default=text("'open'"))
    calendar_event_id: Mapped[str | None] = mapped_column(Text)

    to_person: Mapped[Person | None] = relationship()


class Wish(Fact, Base):
    __tablename__ = "wishes"

    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"))
    item: Mapped[str] = mapped_column(Text)

    person: Mapped[Person] = relationship()


class Birthday(Fact, Base):
    __tablename__ = "birthdays"
    __table_args__ = (
        CheckConstraint("month BETWEEN 1 AND 12", name="ck_birthdays_month"),
        CheckConstraint("day BETWEEN 1 AND 31", name="ck_birthdays_day"),
    )

    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), unique=True)
    month: Mapped[int]
    day: Mapped[int]
    calendar_event_id: Mapped[str | None] = mapped_column(Text)

    person: Mapped[Person] = relationship()


class Call(Timestamped, Base):
    """One row per model, tool or calendar call."""

    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int]
    tokens_in: Mapped[int | None]
    tokens_out: Mapped[int | None]
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 8, asdecimal=False))
    ok: Mapped[bool]
