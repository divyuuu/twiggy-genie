"""Genie's conversations and usage limits"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TABLES = ("genie_chats", "genie_messages", "genie_usage")


def upgrade() -> None:
    # Only new tables, so the version that is already running is not affected.
    op.create_table(
        "genie_chats",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text()),
        sa.Column("confirmation_id", sa.Text()),
        sa.Column("approvals", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("last_order_id", sa.Text()),
        sa.Column("busy_until", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("user_id", name="pk_genie_chats"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_genie_chats_user_id", ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "question IN ('order', 'approval', 'replace_cart')",
            name=op.f("ck_genie_chats_question"),
        ),
    )
    op.create_table(
        "genie_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=False),
        sa.Column("card", JSONB()),
        sa.Column("transcript", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_genie_messages"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_genie_messages_user_id", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_genie_messages_user_id", "genie_messages", ["user_id"])
    op.create_table(
        "genie_usage",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("name", "starts_at", name="pk_genie_usage"),
    )
    # No policies: Supabase's public Data API shows nothing. Our own connection is not limited.
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
