"""Remember the price limit the user stated"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Empty for every existing cart, so the version that is already running is not affected.
    op.add_column("carts", sa.Column("max_total", sa.Integer()))


def downgrade() -> None:
    op.drop_column("carts", "max_total")
