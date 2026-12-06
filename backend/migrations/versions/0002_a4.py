"""A4: accounts (D89), stored uploads (D88), weekly reflections (D90), reminder notifications, call errors.

Revision ID: 0002_a4
Revises: 0001_v2

Additive only: new nullable columns and new tables. Nothing existing is dropped or rewritten.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_a4"
down_revision = "0001_v2"
branch_labels = None
depends_on = None

NEW_TABLES = ["stored_files", "reflections", "notifications"]


CATEGORIES = ("event_poster", "invitation", "ticket", "appointment", "recipe", "note", "receipt", "contact", "other")


def upgrade() -> None:
    # F5 (A4): more screenshot categories.
    op.drop_constraint("ck_screenshot_items_category", "screenshot_items", type_="check")
    allowed = ", ".join(f"'{c}'" for c in CATEGORIES)
    op.create_check_constraint("ck_screenshot_items_category", "screenshot_items", f"category IN ({allowed})")
    op.add_column("users", sa.Column("email", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column("settings", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_unique_constraint("uq_users_email", "users", ["email"])
    op.add_column("calls", sa.Column("error", sa.Text(), nullable=True))

    op.create_table(
        "stored_files",
        sa.Column("name", sa.Text(), primary_key=True),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "reflections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ux_reflections_user_week", "reflections", ["user_id", "week_start"], unique=True)
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("fact_type", sa.Text(), nullable=True),
        sa.Column("fact_id", sa.Integer(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ux_notifications_key", "notifications", ["user_id", "key"], unique=True)
    # Same rule as 0001: RLS on, no policies, so Supabase's anon and authenticated roles see nothing.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    raise NotImplementedError("Recall never downgrades a live database; write a new forward revision instead.")
