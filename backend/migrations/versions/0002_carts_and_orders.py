"""Carts, confirmations and orders"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ALLERGENS = "ARRAY['dairy','egg','gluten','peanut','shellfish','soy','tree_nut']"
# In the order they can be created. Dropped in reverse.
TABLES = ("carts", "cart_items", "orders", "order_items", "confirmations")


def upgrade() -> None:
    op.create_table(
        "carts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Text()),
        sa.Column("extra_allergens", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_carts"),
        sa.UniqueConstraint("user_id", name="uq_carts_user_id"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_carts_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name="fk_carts_restaurant_id"
        ),
        sa.CheckConstraint(
            f"extra_allergens <@ {ALLERGENS}", name=op.f("ck_carts_extra_allergens")
        ),
    )
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("cart_id", "dish_id", name="pk_cart_items"),
        sa.ForeignKeyConstraint(
            ["cart_id"], ["carts.id"], name="fk_cart_items_cart_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], name="fk_cart_items_dish_id"),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name=op.f("ck_cart_items_quantity")),
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("eta", sa.Integer(), nullable=False),
        sa.Column("address", JSONB(), nullable=False),
        sa.Column("placed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name="pk_orders"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_orders_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name="fk_orders_restaurant_id"
        ),
    )
    op.create_index("ix_orders_user_id", "orders", ["user_id"])
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("order_id", "dish_id", name="pk_order_items"),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name="fk_order_items_order_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], name="fk_order_items_dish_id"),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name=op.f("ck_order_items_quantity")),
    )
    op.create_table(
        "confirmations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("cart_hash", sa.Text(), nullable=False),
        sa.Column("items", JSONB(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("address", JSONB(), nullable=False),
        sa.Column("max_total", sa.Integer()),
        sa.Column("approvals_required", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("challenged_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("order_id", sa.Uuid()),
        sa.PrimaryKeyConstraint("id", name="pk_confirmations"),
        sa.UniqueConstraint("order_id", name="uq_confirmations_order_id"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_confirmations_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name="fk_confirmations_order_id"),
        # A second layer under the Python checks.
        sa.CheckConstraint(
            "(used_at IS NULL) = (order_id IS NULL)", name=op.f("ck_confirmations_used")
        ),
        sa.CheckConstraint("total <= max_total", name=op.f("ck_confirmations_max_total")),
    )
    op.create_index("ix_confirmations_user_id", "confirmations", ["user_id"])

    # Same as in 0001: Supabase's Data API can reach these tables, and this blocks it.
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
