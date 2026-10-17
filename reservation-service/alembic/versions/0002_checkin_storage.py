"""Add service-owned check-in timestamp storage.

Revision ID: 0002_checkin_storage
Revises: 0001_reservation_storage
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_checkin_storage"
down_revision = "0001_reservation_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add check-in records without changing existing reservations or allocations."""
    op.create_table(
        "check_ins",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("reservation_id", sa.BigInteger, nullable=False),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["reservation_id"],
            ["reservations.id"],
            name="fk_check_ins_reservation",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("reservation_id", name="uq_check_ins_reservation_id"),
        sa.CheckConstraint("method = 'QR'", name="ck_check_ins_method"),
    )


def downgrade() -> None:
    """Remove the added check-in storage."""
    op.drop_table("check_ins")
