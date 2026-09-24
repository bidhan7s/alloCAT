"""Create the resource catalog required by reservations.

Revision ID: 0003_resource_catalog
Revises: 0002_users
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_resource_catalog"
down_revision = "0002_users"
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("slug", name="uq_categories_slug"),
        sa.UniqueConstraint("id", "kind", name="uq_categories_id_kind"),
        sa.CheckConstraint("kind IN ('room', 'equipment')", name="ck_categories_kind"),
    )
    op.create_table(
        "features",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("slug", name="uq_features_slug"),
    )
    op.create_table(
        "resources",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", sa.String(200), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("operational_status", sa.String(30), nullable=False,
                  server_default="operational"),
        *_timestamps(),
        sa.UniqueConstraint("code", name="uq_resources_code"),
        sa.ForeignKeyConstraint(
            ["category_id", "kind"], ["categories.id", "categories.kind"],
            name="fk_resources_category_kind", ondelete="RESTRICT",
        ),
        sa.CheckConstraint("kind IN ('room', 'equipment')", name="ck_resources_kind"),
        sa.CheckConstraint(
            "(kind = 'room' AND capacity IS NOT NULL AND capacity > 0) OR "
            "(kind = 'equipment' AND capacity IS NULL)", name="ck_resources_capacity",
        ),
        sa.CheckConstraint(
            "operational_status IN ('operational', 'maintenance', 'out_of_service')",
            name="ck_resources_operational_status",
        ),
    )
    op.create_index("ix_resources_category_status", "resources",
                    ["category_id", "operational_status"])
    op.create_index("ix_resources_name_id", "resources", ["name", "id"])
    op.create_index("ix_resources_room_capacity", "resources", ["capacity"],
                    postgresql_where=sa.text("kind = 'room'"))
    op.create_table(
        "resource_features",
        sa.Column("resource_id", sa.BigInteger(),
                  sa.ForeignKey("resources.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("feature_id", sa.BigInteger(),
                  sa.ForeignKey("features.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_resource_features_feature_resource", "resource_features",
                    ["feature_id", "resource_id"])
    # Own the function independently of the reservation migration's trigger.
    op.execute("""
        CREATE FUNCTION set_catalog_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END $$;
    """)
    for table in ("categories", "resources", "features"):
        op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION set_catalog_updated_at()")


def downgrade() -> None:
    op.drop_table("resource_features")
    op.drop_table("resources")
    op.drop_table("features")
    op.drop_table("categories")
    op.execute("DROP FUNCTION set_catalog_updated_at()")
