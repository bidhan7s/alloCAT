"""Track pending confirmation work without notifying historical bookings.

Revision ID: 0005_booking_notification_work
Revises: 0004_notification_storage
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_booking_notification_work"
down_revision = "0004_notification_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reservations", sa.Column(
        "booking_notification_pending", sa.Boolean, nullable=False, server_default=sa.false(),
    ))
    op.create_index(
        "ix_reservations_pending_notification", "reservations", ["id"],
        postgresql_where=sa.text("booking_notification_pending IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index("ix_reservations_pending_notification", table_name="reservations")
    op.drop_column("reservations", "booking_notification_pending")
