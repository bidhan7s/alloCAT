"""Persist booking notice backoff across worker polls and restarts."""

import sqlalchemy as sa
from alembic import op

revision = "0006_booking_notice_retry"
down_revision = ("0005_booking_notification_work", "0004_offer_leave_marker")
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reservations", sa.Column(
        "booking_notification_retry_at", sa.DateTime(timezone=True), nullable=True,
    ))


def downgrade() -> None:
    op.drop_column("reservations", "booking_notification_retry_at")
