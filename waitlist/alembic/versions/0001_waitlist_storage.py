"""Create Waitlist-owned entries and exact-interval queue constraints.

Revision ID: 0001_waitlist_storage
Revises:
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_waitlist_storage"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "waitlist_entries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("resource_id", sa.BigInteger(), nullable=False),
        sa.Column("desired_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("desired_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="WAITING"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("user_id > 0", name="ck_waitlist_entries_user_id"),
        sa.CheckConstraint("resource_id > 0", name="ck_waitlist_entries_resource_id"),
        sa.CheckConstraint("desired_end > desired_start", name="ck_waitlist_entries_time_order"),
        sa.CheckConstraint("isfinite(desired_start) AND isfinite(desired_end)",
                           name="ck_waitlist_entries_finite_times"),
        sa.CheckConstraint(
            "status IN ('WAITING', 'OFFERED', 'CLAIMED', 'OFFER_EXPIRED', 'CANCELLED')",
            name="ck_waitlist_entries_status",
        ),
    )
    op.create_index(
        "uq_waitlist_entries_active_interval", "waitlist_entries",
        ["user_id", "resource_id", "desired_start", "desired_end"], unique=True,
        postgresql_where=sa.text("status IN ('WAITING', 'OFFERED')"),
    )
    op.create_index(
        "ix_waitlist_entries_active_queue", "waitlist_entries",
        ["resource_id", "desired_start", "desired_end", "created_at", "id"],
        postgresql_where=sa.text("status IN ('WAITING', 'OFFERED')"),
    )
    op.execute("""
        CREATE FUNCTION set_waitlist_entries_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END $$;
    """)
    op.execute(
        "CREATE TRIGGER trg_waitlist_entries_updated_at BEFORE UPDATE ON waitlist_entries "
        "FOR EACH ROW EXECUTE FUNCTION set_waitlist_entries_updated_at()"
    )


def downgrade() -> None:
    op.drop_table("waitlist_entries")
    op.execute("DROP FUNCTION set_waitlist_entries_updated_at()")
