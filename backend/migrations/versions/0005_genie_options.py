"""Genie shows options and waits for the user's choice"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

CHECK = op.f("ck_genie_chats_question")


def upgrade() -> None:
    # The version that is already running ignores the column and never writes the new value.
    op.add_column("genie_chats", sa.Column("choice", JSONB()))
    op.drop_constraint(CHECK, "genie_chats")
    op.create_check_constraint(
        CHECK, "genie_chats", "question IN ('order', 'approval', 'replace_cart', 'choice')"
    )


def downgrade() -> None:
    op.execute("UPDATE genie_chats SET question = NULL WHERE question = 'choice'")
    op.drop_constraint(CHECK, "genie_chats")
    op.create_check_constraint(
        CHECK, "genie_chats", "question IN ('order', 'approval', 'replace_cart')"
    )
    op.drop_column("genie_chats", "choice")
