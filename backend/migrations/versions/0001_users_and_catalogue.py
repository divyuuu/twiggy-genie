"""Users, profiles, restaurants and dishes"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

ALLERGENS = "ARRAY['dairy','egg','gluten','peanut','shellfish','soy','tree_nut']"


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text()),
        sa.Column("password_hash", sa.Text()),
        sa.Column("is_test", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("diet", sa.Text(), nullable=False),
        sa.Column("allergens", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("budget", sa.Integer()),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("area", sa.Text()),
        sa.Column("pincode", sa.Text()),
        sa.Column("address", sa.Text()),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("location_source", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", name="pk_profiles"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_profiles_user_id", ondelete="CASCADE"
        ),
        # A second layer under the Python checks: a value the rules do not know is not stored.
        sa.CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f("ck_profiles_diet")
        ),
        sa.CheckConstraint(f"allergens <@ {ALLERGENS}", name=op.f("ck_profiles_allergens")),
        sa.CheckConstraint(
            "location_source IN ('browser', 'geocoded', 'city_centre')",
            name=op.f("ck_profiles_location_source"),
        ),
    )
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("cuisine", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("rating", sa.Double(), nullable=False),
        sa.Column("open_hours", sa.Text(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_restaurants"),
    )
    op.create_index("ix_restaurants_city", "restaurants", ["city"])
    op.create_table(
        "dishes",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("veg_type", sa.Text(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column("allergens", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Double(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_dishes"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name="fk_dishes_restaurant_id"
        ),
        sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name=op.f("ck_dishes_veg_type")),
        sa.CheckConstraint(f"allergens <@ {ALLERGENS}", name=op.f("ck_dishes_allergens")),
    )
    op.create_index("ix_dishes_restaurant_id", "dishes", ["restaurant_id"])

    # Supabase publishes this schema through its Data API. Row level security with no
    # policies blocks that. The app connects as the table owner, which it does not affect.
    for table in ("users", "profiles", "restaurants", "dishes", "alembic_version"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in ("dishes", "restaurants", "profiles", "users"):
        op.drop_table(table)
