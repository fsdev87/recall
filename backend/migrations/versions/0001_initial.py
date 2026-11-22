"""Create the whole schema and seed the demo user.

Revision ID: 0001
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from app.config import get_settings

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    "users", "entries", "people", "person_aliases", "places", "events",
    "event_people", "promises", "wishes", "birthdays", "calls",
]


def _id() -> sa.Column:
    return sa.Column("id", sa.Integer(), primary_key=True)


def _created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _user_id() -> sa.Column:
    return sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


def _person(name: str, ondelete: str, *, unique: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.Integer(),
        sa.ForeignKey("people.id", ondelete=ondelete),
        nullable=ondelete == "SET NULL",
        unique=unique,
    )


def _create_fact_table(name: str, *columns) -> None:
    op.create_table(
        name,
        _id(),
        _user_id(),
        sa.Column("entry_id", sa.Integer(), sa.ForeignKey("entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        _created_at(),
        *columns,
    )
    op.create_index(f"ix_{name}_user_id", name, ["user_id"])
    op.create_index(f"ix_{name}_entry_id", name, ["entry_id"])


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    users = op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        _created_at(),
    )

    op.create_table(
        "entries",
        _id(),
        _user_id(),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("audio_path", sa.Text()),
        sa.Column("transcript", sa.Text()),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("prompt_version", sa.Text()),
        sa.Column("model", sa.Text()),
        sa.Column("embedding", Vector(768)),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', coalesce(transcript, ''))", persisted=True),
        ),
        _created_at(),
        sa.CheckConstraint("status IN ('pending', 'done', 'needs_review', 'failed')", name="ck_entries_status"),
    )
    op.create_index("ix_entries_user_recorded", "entries", ["user_id", "recorded_at"])
    op.create_index("ix_entries_tsv", "entries", ["tsv"], postgresql_using="gin")
    op.create_index(
        "ix_entries_embedding",
        "entries",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table("people", _id(), _user_id(), sa.Column("canonical_name", sa.Text(), nullable=False))
    op.create_index("ix_people_user_id", "people", ["user_id"])

    op.create_table(
        "person_aliases",
        _id(),
        _user_id(),
        _person("person_id", "CASCADE"),
        sa.Column("alias_normalised", sa.Text(), nullable=False),
        sa.UniqueConstraint("user_id", "alias_normalised", name="uq_alias_per_user"),
    )
    op.create_index("ix_person_aliases_person_id", "person_aliases", ["person_id"])

    _create_fact_table(
        "places",
        sa.Column("name", sa.Text(), nullable=False),
        _person("recommended_by_person_id", "SET NULL"),
        sa.Column("note", sa.Text()),
    )
    _create_fact_table(
        "events",
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("event_date", sa.Date()),
        sa.Column("date_phrase", sa.Text()),
        sa.Column("place_id", sa.Integer(), sa.ForeignKey("places.id", ondelete="SET NULL")),
    )
    op.create_table(
        "event_people",
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("people.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_event_people_person_id", "event_people", ["person_id"])

    _create_fact_table(
        "promises",
        _person("to_person_id", "SET NULL"),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("date_phrase", sa.Text()),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("calendar_event_id", sa.Text()),
        sa.CheckConstraint("status IN ('open', 'done')", name="ck_promises_status"),
    )
    _create_fact_table("wishes", _person("person_id", "CASCADE"), sa.Column("item", sa.Text(), nullable=False))
    _create_fact_table(
        "birthdays",
        _person("person_id", "CASCADE", unique=True),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("day", sa.Integer(), nullable=False),
        sa.Column("calendar_event_id", sa.Text()),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name="ck_birthdays_month"),
        sa.CheckConstraint("day BETWEEN 1 AND 31", name="ck_birthdays_day"),
    )

    op.create_table(
        "calls",
        _id(),
        sa.Column("entry_id", sa.Integer(), sa.ForeignKey("entries.id", ondelete="SET NULL")),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("model", sa.Text()),
        sa.Column("prompt_version", sa.Text()),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("tokens_in", sa.Integer()),
        sa.Column("tokens_out", sa.Integer()),
        sa.Column("cost_usd", sa.Numeric(12, 8)),
        sa.Column("ok", sa.Boolean(), nullable=False),
        _created_at(),
    )
    op.create_index("ix_calls_entry_id", "calls", ["entry_id"])

    # Supabase serves the public schema over REST to anyone with the anon key. RLS with no policies
    # shuts that door; the backend connects as the table owner, which is not subject to RLS.
    for table in [*TABLES, "alembic_version"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    op.bulk_insert(users, [{"id": get_settings().demo_user_id, "name": "Demo User"}])


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    # The vector extension stays: other schemas in the same database may use it.
