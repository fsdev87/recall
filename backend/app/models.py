"""SPEC section 5, table for table. See SPEC "Decisions" for nullability choices."""

import datetime as dt
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    LargeBinary,
    Column,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Table,
    Text,
    Time,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from app.db import Base

EMBEDDING_DIM = 768

ENTRY_KINDS = ("voice", "text", "screenshot")
ENTRY_STATUSES = ("processing", "review", "committed", "failed")
FACT_STATUSES = ("pending", "confirmed", "rejected", "superseded")
CHANGE_REASONS = ("extraction", "user_edit", "correction", "entry_edit")
ALIAS_SOURCES = ("user", "extraction")
RESOLUTIONS = ("auto", "user_confirmed", "new_person", "unresolved")
EVENT_TYPES = ("meeting", "occasion", "other")
MODALITIES = ("happened", "planned", "tentative", "cancelled")
DIRECTIONS = ("i_owe", "owed_to_me")
COMMITMENT_STATES = ("open", "done", "cancelled")
DATE_KINDS = ("birthday", "anniversary", "other")
CATEGORIES = (  # A4 added appointment, receipt, contact
    "event_poster", "invitation", "ticket", "appointment", "recipe", "note", "receipt", "contact", "other"
)
FACT_TYPES = ("event", "place", "commitment", "wish", "important_date", "screenshot_item")
CONFLICT_STATUSES = ("open", "resolved")
CONFLICT_RESOLUTIONS = ("a", "b", "both_valid", "edited")
SUGGESTION_ACTIONS = ("create", "update", "delete")
SUGGESTION_STATUSES = ("suggested", "approved", "dismissed", "created", "failed", "stale")
CORRECTION_STATUSES = ("proposed", "applied", "dismissed")
ACTORS = ("user", "system", "agent")


def one_of(table: str, column: str, values: tuple[str, ...]) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"ck_{table}_{column}")


def fact_checks(table: str, *extra: CheckConstraint) -> tuple[CheckConstraint, ...]:
    return (one_of(table, "status", FACT_STATUSES), one_of(table, "change_reason", CHANGE_REASONS), *extra)


class Created:
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=10
    )


# sort_order keeps inherited columns first in the table, in SPEC order.
class Owned:
    id: Mapped[int] = mapped_column(primary_key=True, sort_order=-30)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, sort_order=-29
    )


class Fact(Owned, Created):
    """The columns common to every fact. An edit is a new row that supersedes the old one (R4)."""

    entry_id: Mapped[int] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), index=True, sort_order=-28
    )
    source_span: Mapped[str] = mapped_column(Text, sort_order=-27)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default=text("'pending'"), sort_order=-26)
    version: Mapped[int] = mapped_column(default=1, server_default=text("1"), sort_order=-25)
    change_reason: Mapped[str | None] = mapped_column(Text, sort_order=-23)
    confirmed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), sort_order=11)

    @declared_attr
    def supersedes_id(cls) -> Mapped[int | None]:
        return mapped_column(
            ForeignKey(f"{cls.__tablename__}.id", ondelete="SET NULL"), index=True, sort_order=-24
        )


# ---------- Users, entries ----------


class User(Created, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    # A4 (D89): sign-in. Eval personas and the A3 demo user may have no email or password.
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    # {"reflection_email": bool, "reminder_email": bool, "email_to": str | None}
    settings: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'"))


class UserAnchor(Owned, Base):
    __tablename__ = "user_anchors"

    name: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    date: Mapped[dt.date | None] = mapped_column(Date)


class Entry(Created, Base):
    __tablename__ = "entries"
    __table_args__ = (
        one_of("entries", "kind", ENTRY_KINDS),
        one_of("entries", "status", ENTRY_STATUSES),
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
    kind: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    audio_path: Mapped[str | None] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(Text)
    raw_text: Mapped[str | None] = mapped_column(Text)  # null until transcribed
    status: Mapped[str] = mapped_column(Text, default="processing", server_default=text("'processing'"))
    prompt_version: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), deferred=True)
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(raw_text, ''))", persisted=True),
        deferred=True,
    )

    # passive_deletes leaves the cascade to Postgres (ON DELETE CASCADE).
    mentions: Mapped[list["Mention"]] = relationship(passive_deletes=True, order_by="Mention.id")
    events: Mapped[list["Event"]] = relationship(passive_deletes=True, order_by="Event.id")
    places: Mapped[list["Place"]] = relationship(passive_deletes=True, order_by="Place.id")
    commitments: Mapped[list["Commitment"]] = relationship(
        passive_deletes=True, order_by="Commitment.id", foreign_keys="Commitment.entry_id"
    )
    wishes: Mapped[list["Wish"]] = relationship(passive_deletes=True, order_by="Wish.id")
    important_dates: Mapped[list["ImportantDate"]] = relationship(passive_deletes=True, order_by="ImportantDate.id")
    screenshot_items: Mapped[list["ScreenshotItem"]] = relationship(
        passive_deletes=True, order_by="ScreenshotItem.id"
    )


class EntryRevision(Created, Base):
    __tablename__ = "entry_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    raw_text: Mapped[str] = mapped_column(Text)


# ---------- Identity ----------


class Person(Owned, Created, Base):
    __tablename__ = "people"

    display_name: Mapped[str] = mapped_column(Text)
    disambiguator: Mapped[str | None] = mapped_column(Text)
    relation: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))

    aliases: Mapped[list["PersonAlias"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class PersonAlias(Base):
    __tablename__ = "person_aliases"
    # Deliberately not unique: one alias may point to several people (R5).
    __table_args__ = (
        one_of("person_aliases", "source", ALIAS_SOURCES),
        Index("ix_person_aliases_user_alias", "user_id", "alias_normalised"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    alias_normalised: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, default="extraction", server_default=text("'extraction'"))


class Mention(Owned, Base):
    __tablename__ = "mentions"
    __table_args__ = (one_of("mentions", "resolution", RESOLUTIONS),)

    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    surface_text: Mapped[str] = mapped_column(Text)
    source_span: Mapped[str] = mapped_column(Text)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"), index=True)
    resolution: Mapped[str] = mapped_column(Text)
    # {"people": [candidate, ...], "facts": [{"type", "id", "role"}, ...]}, see schemas.MentionCandidates
    candidates: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'"))
    score: Mapped[float | None]


# ---------- Facts ----------


event_people = Table(
    "event_people",
    Base.metadata,
    Column("event_id", ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
    Column("person_id", ForeignKey("people.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Place(Fact, Base):
    __tablename__ = "places"
    __table_args__ = fact_checks("places")

    name: Mapped[str] = mapped_column(Text)
    place_type: Mapped[str | None] = mapped_column(Text)
    recommended_by_person_id: Mapped[int | None] = mapped_column(
        ForeignKey("people.id", ondelete="SET NULL"), index=True
    )
    note: Mapped[str | None] = mapped_column(Text)

    recommended_by: Mapped[Person | None] = relationship(lazy="joined")


class Event(Fact, Base):
    __tablename__ = "events"
    __table_args__ = fact_checks(
        "events", one_of("events", "event_type", EVENT_TYPES), one_of("events", "modality", MODALITIES)
    )

    description: Mapped[str] = mapped_column(Text)
    event_type: Mapped[str] = mapped_column(Text)
    event_date: Mapped[dt.date | None] = mapped_column(Date)
    event_time: Mapped[dt.time | None] = mapped_column(Time)
    date_phrase: Mapped[str | None] = mapped_column(Text)
    date_resolved: Mapped[bool] = mapped_column(default=False, server_default=false())
    modality: Mapped[str] = mapped_column(Text)
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id", ondelete="SET NULL"))

    place: Mapped[Place | None] = relationship(lazy="joined")
    people: Mapped[list[Person]] = relationship(secondary=event_people, passive_deletes=True, lazy="selectin")


class Commitment(Fact, Base):
    __tablename__ = "commitments"
    __table_args__ = fact_checks(
        "commitments",
        one_of("commitments", "direction", DIRECTIONS),
        one_of("commitments", "state", COMMITMENT_STATES),
    )

    description: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(Text)
    counterpart_person_id: Mapped[int | None] = mapped_column(
        ForeignKey("people.id", ondelete="SET NULL"), index=True
    )
    due_date: Mapped[dt.date | None] = mapped_column(Date)
    date_phrase: Mapped[str | None] = mapped_column(Text)
    date_resolved: Mapped[bool] = mapped_column(default=False, server_default=false())
    state: Mapped[str] = mapped_column(Text, default="open", server_default=text("'open'"))
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by_entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="SET NULL"))

    counterpart: Mapped[Person | None] = relationship(lazy="joined")


class Wish(Fact, Base):
    __tablename__ = "wishes"
    # person_id may be empty while the name awaits review, never once confirmed.
    __table_args__ = fact_checks(
        "wishes",
        CheckConstraint("status <> 'confirmed' OR person_id IS NOT NULL", name="ck_wishes_confirmed_complete"),
    )

    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    item: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)

    person: Mapped[Person | None] = relationship(lazy="joined")


class ImportantDate(Fact, Base):
    __tablename__ = "important_dates"
    __table_args__ = fact_checks(
        "important_dates",
        one_of("important_dates", "kind", DATE_KINDS),
        CheckConstraint("month BETWEEN 1 AND 12", name="ck_important_dates_month"),
        CheckConstraint("day BETWEEN 1 AND 31", name="ck_important_dates_day"),
        CheckConstraint(
            "status <> 'confirmed' OR (person_id IS NOT NULL AND month IS NOT NULL AND day IS NOT NULL)",
            name="ck_important_dates_confirmed_complete",
        ),
    )

    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    month: Mapped[int | None]
    day: Mapped[int | None]
    year: Mapped[int | None]

    person: Mapped[Person | None] = relationship(lazy="joined")


class ScreenshotItem(Fact, Base):
    __tablename__ = "screenshot_items"
    __table_args__ = fact_checks("screenshot_items", one_of("screenshot_items", "category", CATEGORIES))

    category: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    event_date: Mapped[dt.date | None] = mapped_column(Date)
    event_time: Mapped[dt.time | None] = mapped_column(Time)
    venue: Mapped[str | None] = mapped_column(Text)
    fields: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'"))


FACT_MODELS = {
    "event": Event,
    "place": Place,
    "commitment": Commitment,
    "wish": Wish,
    "important_date": ImportantDate,
    "screenshot_item": ScreenshotItem,
}


# ---------- Workflow ----------


class Conflict(Owned, Created, Base):
    __tablename__ = "conflicts"
    __table_args__ = (
        one_of("conflicts", "fact_type", FACT_TYPES),
        one_of("conflicts", "status", CONFLICT_STATUSES),
        one_of("conflicts", "resolution", CONFLICT_RESOLUTIONS),
    )

    fact_type: Mapped[str] = mapped_column(Text)
    fact_a_id: Mapped[int]
    fact_b_id: Mapped[int]
    field: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="open", server_default=text("'open'"))
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class CalendarSuggestion(Owned, Created, Base):
    __tablename__ = "calendar_suggestions"
    __table_args__ = (
        one_of("calendar_suggestions", "source_fact_type", FACT_TYPES),
        one_of("calendar_suggestions", "action", SUGGESTION_ACTIONS),
        one_of("calendar_suggestions", "status", SUGGESTION_STATUSES),
    )

    # Nullable: a delete suggestion has to outlive the entry it came from (R9).
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="SET NULL"), index=True)
    source_fact_type: Mapped[str] = mapped_column(Text)
    source_fact_id: Mapped[int]
    action: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    start_date: Mapped[dt.date] = mapped_column(Date)
    start_time: Mapped[dt.time | None] = mapped_column(Time)
    all_day: Mapped[bool] = mapped_column(default=True, server_default=true())
    recurrence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="suggested", server_default=text("'suggested'"))
    calendar_event_id: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class PendingCorrection(Owned, Created, Base):
    __tablename__ = "pending_corrections"
    __table_args__ = (
        one_of("pending_corrections", "fact_type", FACT_TYPES),
        one_of("pending_corrections", "status", CORRECTION_STATUSES),
    )

    input_text: Mapped[str] = mapped_column(Text)
    fact_type: Mapped[str] = mapped_column(Text)
    fact_id: Mapped[int]
    field: Mapped[str] = mapped_column(Text)
    old_value: Mapped[object | None] = mapped_column(JSONB(none_as_null=True))
    new_value: Mapped[object | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(Text, default="proposed", server_default=text("'proposed'"))


class AuditLog(Owned, Created, Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        one_of("audit_log", "actor", ACTORS),
        Index("ix_audit_log_target", "target_type", "target_id"),
    )

    actor: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[int | None]
    before: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class Call(Created, Base):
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
    # A4: the exception type of a failed call (never its message, which can hold user text).
    error: Mapped[str | None] = mapped_column(Text)


class StoredFile(Created, Base):
    """Upload bytes when STORAGE_BACKEND=database (D88). Owned through the entry that names the file."""

    __tablename__ = "stored_files"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    content_type: Mapped[str] = mapped_column(Text)
    size: Mapped[int]
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Reflection(Owned, Created, Base):
    """F7: one weekly reflection, built from confirmed facts only (D90)."""

    __tablename__ = "reflections"
    __table_args__ = (Index("ux_reflections_user_week", "user_id", "week_start", unique=True),)

    week_start: Mapped[dt.date] = mapped_column(Date)
    # {"sections": [...], "facts": [...]} as built by services/reflection.py
    content: Mapped[dict] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    emailed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Owned, Created, Base):
    """F6 reminder notifications: one row per (fact, reason, day), so nothing is sent twice."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ux_notifications_key", "user_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(Text)  # e.g. "commitment:12:due:2026-12-10"
    kind: Mapped[str] = mapped_column(Text)  # due_soon | overdue | birthday | event_soon
    title: Mapped[str] = mapped_column(Text)
    due_date: Mapped[dt.date | None] = mapped_column(Date)
    fact_type: Mapped[str | None] = mapped_column(Text)
    fact_id: Mapped[int | None]
    read_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    emailed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
