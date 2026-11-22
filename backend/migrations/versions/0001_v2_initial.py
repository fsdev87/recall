"""SPEC v2 initial schema: every table in section 5, the demo user and the anchor names.

Revision ID: 0001_v2
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from app.config import get_settings

# Not "0001": a database still on the v1 schema must fail loudly instead of looking up to date.
revision = "0001_v2"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    "users",
    "audit_log",
    "conflicts",
    "entries",
    "pending_corrections",
    "people",
    "user_anchors",
    "calendar_suggestions",
    "calls",
    "commitments",
    "entry_revisions",
    "important_dates",
    "mentions",
    "person_aliases",
    "places",
    "screenshot_items",
    "wishes",
    "events",
    "event_people",
]

# Names only. The user fills in the dates, and until then "after Eid" stays unresolved.
ANCHORS = [
    ("Eid", ["eid"]),
    ("exams end", ["exams", "finals", "end of exams"]),
    ("mids", ["midterms", "mid terms", "mid exams"]),
    ("semester start", ["new semester", "start of semester", "semester starts"]),
]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=True),
        sa.Column("before", postgresql.JSONB(), nullable=True),
        sa.Column("after", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("actor IN ('user', 'system', 'agent')", name="ck_audit_log_actor"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_target", "audit_log", ["target_type", "target_id"], unique=False)
    op.create_index(op.f("ix_audit_log_user_id"), "audit_log", ["user_id"], unique=False)
    op.create_table(
        "conflicts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("fact_type", sa.Text(), nullable=False),
        sa.Column("fact_a_id", sa.Integer(), nullable=False),
        sa.Column("fact_b_id", sa.Integer(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "fact_type IN ('event', 'place', 'commitment', 'wish', 'important_date', 'screenshot_item')",
            name="ck_conflicts_fact_type",
        ),
        sa.CheckConstraint("resolution IN ('a', 'b', 'both_valid', 'edited')", name="ck_conflicts_resolution"),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_conflicts_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_conflicts_user_id"), "conflicts", ["user_id"], unique=False)
    op.create_table(
        "entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("audio_path", sa.Text(), nullable=True),
        sa.Column("image_path", sa.Text(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'processing'"), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("embedding", Vector(768), nullable=True),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', coalesce(raw_text, ''))", persisted=True),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kind IN ('voice', 'text', 'screenshot')", name="ck_entries_kind"),
        sa.CheckConstraint("status IN ('processing', 'review', 'committed', 'failed')", name="ck_entries_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_entries_embedding",
        "entries",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index("ix_entries_tsv", "entries", ["tsv"], unique=False, postgresql_using="gin")
    op.create_index("ix_entries_user_recorded", "entries", ["user_id", "recorded_at"], unique=False)
    op.create_table(
        "pending_corrections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column("fact_type", sa.Text(), nullable=False),
        sa.Column("fact_id", sa.Integer(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("old_value", postgresql.JSONB(), nullable=True),
        sa.Column("new_value", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'proposed'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "fact_type IN ('event', 'place', 'commitment', 'wish', 'important_date', 'screenshot_item')",
            name="ck_pending_corrections_fact_type",
        ),
        sa.CheckConstraint("status IN ('proposed', 'applied', 'dismissed')", name="ck_pending_corrections_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_pending_corrections_user_id"), "pending_corrections", ["user_id"], unique=False)
    op.create_table(
        "people",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("disambiguator", sa.Text(), nullable=True),
        sa.Column("relation", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("merged_into_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["merged_into_id"], ["people.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_people_user_id"), "people", ["user_id"], unique=False)
    op.create_table(
        "user_anchors",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_anchors_user_id"), "user_anchors", ["user_id"], unique=False)
    op.create_table(
        "calendar_suggestions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=True),
        sa.Column("source_fact_type", sa.Text(), nullable=False),
        sa.Column("source_fact_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("all_day", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("recurrence", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'suggested'"), nullable=False),
        sa.Column("calendar_event_id", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("action IN ('create', 'update', 'delete')", name="ck_calendar_suggestions_action"),
        sa.CheckConstraint(
            "source_fact_type IN ('event', 'place', 'commitment', 'wish', 'important_date', 'screenshot_item')",
            name="ck_calendar_suggestions_source_fact_type",
        ),
        sa.CheckConstraint(
            "status IN ('suggested', 'approved', 'dismissed', 'created', 'failed', 'stale')",
            name="ck_calendar_suggestions_status",
        ),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_calendar_suggestions_entry_id"), "calendar_suggestions", ["entry_id"], unique=False)
    op.create_index(op.f("ix_calendar_suggestions_user_id"), "calendar_suggestions", ["user_id"], unique=False)
    op.create_table(
        "calls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=8, asdecimal=False), nullable=True),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_calls_entry_id"), "calls", ["entry_id"], unique=False)
    op.create_table(
        "commitments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("counterpart_person_id", sa.Integer(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("date_phrase", sa.Text(), nullable=True),
        sa.Column("date_resolved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_by_entry_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "change_reason IN ('extraction', 'user_edit', 'correction', 'entry_edit')",
            name="ck_commitments_change_reason",
        ),
        sa.CheckConstraint("direction IN ('i_owe', 'owed_to_me')", name="ck_commitments_direction"),
        sa.CheckConstraint("state IN ('open', 'done', 'cancelled')", name="ck_commitments_state"),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'superseded')", name="ck_commitments_status"
        ),
        sa.ForeignKeyConstraint(["completed_by_entry_id"], ["entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["counterpart_person_id"], ["people.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supersedes_id"], ["commitments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_commitments_counterpart_person_id"), "commitments", ["counterpart_person_id"], unique=False
    )
    op.create_index(op.f("ix_commitments_entry_id"), "commitments", ["entry_id"], unique=False)
    op.create_index(op.f("ix_commitments_supersedes_id"), "commitments", ["supersedes_id"], unique=False)
    op.create_index(op.f("ix_commitments_user_id"), "commitments", ["user_id"], unique=False)
    op.create_table(
        "entry_revisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_entry_revisions_entry_id"), "entry_revisions", ["entry_id"], unique=False)
    op.create_table(
        "important_dates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("person_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=True),
        sa.Column("day", sa.Integer(), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "change_reason IN ('extraction', 'user_edit', 'correction', 'entry_edit')",
            name="ck_important_dates_change_reason",
        ),
        sa.CheckConstraint("kind IN ('birthday', 'anniversary', 'other')", name="ck_important_dates_kind"),
        sa.CheckConstraint(
            "status <> 'confirmed' OR (person_id IS NOT NULL AND month IS NOT NULL AND day IS NOT NULL)",
            name="ck_important_dates_confirmed_complete",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'superseded')", name="ck_important_dates_status"
        ),
        sa.CheckConstraint("day BETWEEN 1 AND 31", name="ck_important_dates_day"),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name="ck_important_dates_month"),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supersedes_id"], ["important_dates.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_important_dates_entry_id"), "important_dates", ["entry_id"], unique=False)
    op.create_index(op.f("ix_important_dates_person_id"), "important_dates", ["person_id"], unique=False)
    op.create_index(op.f("ix_important_dates_supersedes_id"), "important_dates", ["supersedes_id"], unique=False)
    op.create_index(op.f("ix_important_dates_user_id"), "important_dates", ["user_id"], unique=False)
    op.create_table(
        "mentions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("surface_text", sa.Text(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=False),
        sa.Column("candidates", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "resolution IN ('auto', 'user_confirmed', 'new_person', 'unresolved')", name="ck_mentions_resolution"
        ),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_mentions_entry_id"), "mentions", ["entry_id"], unique=False)
    op.create_index(op.f("ix_mentions_person_id"), "mentions", ["person_id"], unique=False)
    op.create_index(op.f("ix_mentions_user_id"), "mentions", ["user_id"], unique=False)
    op.create_table(
        "person_aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=False),
        sa.Column("alias_normalised", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'extraction'"), nullable=False),
        sa.CheckConstraint("source IN ('user', 'extraction')", name="ck_person_aliases_source"),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_person_aliases_person_id"), "person_aliases", ["person_id"], unique=False)
    op.create_index("ix_person_aliases_user_alias", "person_aliases", ["user_id", "alias_normalised"], unique=False)
    op.create_table(
        "places",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("place_type", sa.Text(), nullable=True),
        sa.Column("recommended_by_person_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "change_reason IN ('extraction', 'user_edit', 'correction', 'entry_edit')", name="ck_places_change_reason"
        ),
        sa.CheckConstraint("status IN ('pending', 'confirmed', 'rejected', 'superseded')", name="ck_places_status"),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recommended_by_person_id"], ["people.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["supersedes_id"], ["places.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_places_entry_id"), "places", ["entry_id"], unique=False)
    op.create_index(op.f("ix_places_recommended_by_person_id"), "places", ["recommended_by_person_id"], unique=False)
    op.create_index(op.f("ix_places_supersedes_id"), "places", ["supersedes_id"], unique=False)
    op.create_index(op.f("ix_places_user_id"), "places", ["user_id"], unique=False)
    op.create_table(
        "screenshot_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("event_time", sa.Time(), nullable=True),
        sa.Column("venue", sa.Text(), nullable=True),
        sa.Column("fields", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "category IN ('event_poster', 'invitation', 'ticket', 'recipe', 'note', 'other')",
            name="ck_screenshot_items_category",
        ),
        sa.CheckConstraint(
            "change_reason IN ('extraction', 'user_edit', 'correction', 'entry_edit')",
            name="ck_screenshot_items_change_reason",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'superseded')", name="ck_screenshot_items_status"
        ),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supersedes_id"], ["screenshot_items.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_screenshot_items_entry_id"), "screenshot_items", ["entry_id"], unique=False)
    op.create_index(op.f("ix_screenshot_items_supersedes_id"), "screenshot_items", ["supersedes_id"], unique=False)
    op.create_index(op.f("ix_screenshot_items_user_id"), "screenshot_items", ["user_id"], unique=False)
    op.create_table(
        "wishes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("person_id", sa.Integer(), nullable=True),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "change_reason IN ('extraction', 'user_edit', 'correction', 'entry_edit')", name="ck_wishes_change_reason"
        ),
        sa.CheckConstraint("status <> 'confirmed' OR person_id IS NOT NULL", name="ck_wishes_confirmed_complete"),
        sa.CheckConstraint("status IN ('pending', 'confirmed', 'rejected', 'superseded')", name="ck_wishes_status"),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supersedes_id"], ["wishes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_wishes_entry_id"), "wishes", ["entry_id"], unique=False)
    op.create_index(op.f("ix_wishes_person_id"), "wishes", ["person_id"], unique=False)
    op.create_index(op.f("ix_wishes_supersedes_id"), "wishes", ["supersedes_id"], unique=False)
    op.create_index(op.f("ix_wishes_user_id"), "wishes", ["user_id"], unique=False)
    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("source_span", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("event_time", sa.Time(), nullable=True),
        sa.Column("date_phrase", sa.Text(), nullable=True),
        sa.Column("date_resolved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("modality", sa.Text(), nullable=False),
        sa.Column("place_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "change_reason IN ('extraction', 'user_edit', 'correction', 'entry_edit')", name="ck_events_change_reason"
        ),
        sa.CheckConstraint("event_type IN ('meeting', 'occasion', 'other')", name="ck_events_event_type"),
        sa.CheckConstraint("modality IN ('happened', 'planned', 'tentative', 'cancelled')", name="ck_events_modality"),
        sa.CheckConstraint("status IN ('pending', 'confirmed', 'rejected', 'superseded')", name="ck_events_status"),
        sa.ForeignKeyConstraint(["entry_id"], ["entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["place_id"], ["places.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["supersedes_id"], ["events.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_events_entry_id"), "events", ["entry_id"], unique=False)
    op.create_index(op.f("ix_events_supersedes_id"), "events", ["supersedes_id"], unique=False)
    op.create_index(op.f("ix_events_user_id"), "events", ["user_id"], unique=False)
    op.create_table(
        "event_people",
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id", "person_id"),
    )
    op.create_index(op.f("ix_event_people_person_id"), "event_people", ["person_id"], unique=False)

    # Supabase serves the public schema over REST to anyone with the anon key. RLS with no policies
    # shuts that door; the backend connects as the table owner, which is not subject to RLS.
    for table in [*TABLES, "alembic_version"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    user_id = get_settings().demo_user_id
    users = sa.table("users", sa.column("id", sa.Uuid()), sa.column("name", sa.Text()))
    op.bulk_insert(users, [{"id": user_id, "name": "Demo User"}])
    anchors = sa.table(
        "user_anchors",
        sa.column("user_id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("aliases", postgresql.ARRAY(sa.Text())),
        sa.column("date", sa.Date()),
    )
    op.bulk_insert(
        anchors, [{"user_id": user_id, "name": name, "aliases": aliases, "date": None} for name, aliases in ANCHORS]
    )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    # The vector extension stays: other schemas in the same database may use it.
