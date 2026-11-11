"""Store Waitlist selection and acknowledgment results.

Revision ID: 0002_waitlist_operations
Revises: 0001_waitlist_storage
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_waitlist_operations"
down_revision = "0001_waitlist_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "waitlist_operations",
        sa.Column("operation_type", sa.String(16), nullable=False),
        sa.Column("operation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("request_payload", postgresql.JSONB(), nullable=False),
        sa.Column("response_payload", postgresql.JSONB(), nullable=False),
        sa.Column("http_status", sa.SmallInteger(), nullable=False),
        sa.Column("entry_id", sa.BigInteger(), nullable=True),
        sa.Column("offer_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("operation_type", "operation_id"),
        sa.CheckConstraint(
            "operation_type IN ('SELECT', 'ACKNOWLEDGE')",
            name="ck_waitlist_operations_type",
        ),
        sa.CheckConstraint(
            "http_status IN (200, 409)", name="ck_waitlist_operations_http_status",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(request_payload) = 'object'",
            name="ck_waitlist_operations_request_object",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(response_payload) = 'object'",
            name="ck_waitlist_operations_response_object",
        ),
        sa.CheckConstraint("entry_id > 0", name="ck_waitlist_operations_entry_id"),
        sa.CheckConstraint("offer_id > 0", name="ck_waitlist_operations_offer_id"),
        sa.CheckConstraint(
            "operation_type != 'SELECT' OR offer_id IS NULL",
            name="ck_waitlist_operations_selection_offer",
        ),
        sa.CheckConstraint(
            "operation_type != 'ACKNOWLEDGE' OR http_status != 200 "
            "OR (entry_id IS NOT NULL AND offer_id IS NOT NULL)",
            name="ck_waitlist_operations_acknowledgment_ids",
        ),
    )
    with op.get_context().autocommit_block():
        op.create_index(
            "uq_waitlist_operations_acknowledged_entry", "waitlist_operations",
            ["entry_id"], unique=True,
            postgresql_where=sa.text("operation_type = 'ACKNOWLEDGE' AND http_status = 200"),
            postgresql_concurrently=True,
        )
        op.create_index(
            "uq_waitlist_operations_acknowledged_offer", "waitlist_operations",
            ["offer_id"], unique=True,
            postgresql_where=sa.text("operation_type = 'ACKNOWLEDGE' AND http_status = 200"),
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(
            "uq_waitlist_operations_acknowledged_offer", table_name="waitlist_operations",
            postgresql_concurrently=True,
        )
        op.drop_index(
            "uq_waitlist_operations_acknowledged_entry", table_name="waitlist_operations",
            postgresql_concurrently=True,
        )
    op.drop_table("waitlist_operations")
