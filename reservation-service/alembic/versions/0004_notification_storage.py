"""Add durable, deduplicated in-app notification storage.

Revision ID: 0004_notification_storage
Revises: 0003_protected_queue_storage
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_notification_storage"
down_revision = "0003_protected_queue_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("user_id", sa.BigInteger, nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("event_id", sa.BigInteger, nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "user_id", "event_type", "event_id",
            name="uq_notifications_recipient_event",
        ),
        sa.CheckConstraint(
            "event_type IN ('BOOKING_CONFIRMED', 'OFFER_READY', 'ROOM_CHECKIN_REMINDER')",
            name="ck_notifications_event_type",
        ),
        sa.CheckConstraint(
            "user_id > 0 AND event_id > 0", name="ck_notifications_positive_ids",
        ),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_notifications_payload"),
        sa.CheckConstraint(
            "isfinite(created_at) AND "
            "(read_at IS NULL OR (isfinite(read_at) AND read_at >= created_at))",
            name="ck_notifications_read_time",
        ),
    )
    op.create_index(
        "ix_notifications_user_created", "notifications", ["user_id", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_table("notifications")
