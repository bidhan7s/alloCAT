"""Create resources according to the primary database schema.

Revision ID: 0003_resource_catalog
Revises: 0002_users

Edited in place by request. Already-applied copies require a separate database
update; upgrading to head does not rerun this revision.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0003_resource_catalog"
down_revision = "0002_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A CHECK cannot contain a subquery directly. Require lowercase, trimmed,
    # nonempty feature names; reject null elements and multidimensional arrays.
    op.execute("""
        CREATE FUNCTION resource_features_valid(items text[]) RETURNS boolean
        LANGUAGE sql IMMUTABLE STRICT AS $$
            SELECT coalesce(array_ndims(items), 1) = 1 AND NOT EXISTS (
                SELECT 1 FROM unnest(items) AS feature
                WHERE feature IS NULL OR btrim(feature) = ''
                   OR feature <> lower(btrim(feature))
            );
        $$;
    """)
    op.create_table(
        "resources",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("equipment_type", sa.String(40), nullable=True),
        sa.Column("location", sa.String(120), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("features", ARRAY(sa.Text()), nullable=False,
                  server_default=sa.text("'{}'::text[]")),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_resources_name_nonempty"),
        sa.CheckConstraint("btrim(category) <> ''", name="ck_resources_category_nonempty"),
        sa.CheckConstraint("btrim(location) <> ''", name="ck_resources_location_nonempty"),
        sa.CheckConstraint("kind IN ('ROOM', 'EQUIPMENT')", name="ck_resources_kind"),
        sa.CheckConstraint(
            "(kind = 'ROOM' AND capacity IS NOT NULL AND capacity > 0) OR "
            "(kind = 'EQUIPMENT' AND capacity IS NULL)", name="ck_resources_capacity",
        ),
        sa.CheckConstraint(
            "(kind = 'ROOM' AND equipment_type IS NULL) OR "
            "(kind = 'EQUIPMENT' AND equipment_type IS NOT NULL "
            "AND btrim(equipment_type) <> '')", name="ck_resources_equipment_type",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'DISABLED', 'MAINTENANCE', 'RETIRED')",
            name="ck_resources_status",
        ),
        sa.CheckConstraint("resource_features_valid(features)", name="ck_resources_features"),
    )
    op.create_index("ix_resources_category_status", "resources", ["category", "status"])
    op.create_index("ix_resources_equipment_type_status", "resources", ["equipment_type", "status"])
    op.create_index("ix_resources_room_capacity", "resources", ["capacity"],
                    postgresql_where=sa.text("kind = 'ROOM'"))
    op.create_index("ix_resources_features", "resources", ["features"], postgresql_using="gin")
    op.execute("""
        CREATE FUNCTION set_resources_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER trg_resources_updated_at BEFORE UPDATE ON resources "
               "FOR EACH ROW EXECUTE FUNCTION set_resources_updated_at()")


def downgrade() -> None:
    op.drop_table("resources")
    op.execute("DROP FUNCTION set_resources_updated_at()")
    op.execute("DROP FUNCTION resource_features_valid(text[])")
