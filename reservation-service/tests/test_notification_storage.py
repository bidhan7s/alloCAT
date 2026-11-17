"""Notification persistence and migration checks against isolated PostgreSQL."""

from datetime import UTC, datetime, timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

CREATED = datetime(2030, 1, 6, 14, tzinfo=UTC)


@pytest.fixture(name="storage", scope="module")
def storage_fixture(notification_storage):
    return notification_storage


@pytest.fixture(name="db")
def db_fixture(notification_db):
    return notification_db


def notice(**changes):
    from app.models import Notification

    values = dict(
        user_id=7, event_type="BOOKING_CONFIRMED", event_id=120,
        payload={"resource_id": "1", "reservation_id": "120"},
    )
    return Notification(**(values | changes))


def test_notification_survives_new_session_with_unread_default(db):
    from app.models import Notification

    saved = notice()
    db.add(saved)
    db.commit()
    with Session(db.get_bind()) as restarted:
        loaded = restarted.get(Notification, saved.id)
        assert loaded.user_id == 7
        assert loaded.payload == {"resource_id": "1", "reservation_id": "120"}
        assert loaded.created_at.utcoffset() == timedelta(0)
        assert loaded.read_at is None


def test_duplicate_retry_cannot_replace_original_payload(db):
    from app.models import Notification

    db.add(notice())
    db.commit()
    db.add(notice(payload={"resource_id": "999"}))
    with pytest.raises(IntegrityError, match="uq_notifications_recipient_event"):
        db.commit()
    db.rollback()
    saved = db.scalars(select(Notification)).all()
    assert len(saved) == 1
    assert saved[0].payload["resource_id"] == "1"


def test_distinct_recipient_type_or_event_can_coexist(db):
    from app.models import Notification

    db.add_all([
        notice(), notice(user_id=8), notice(event_id=121),
        notice(event_type="ROOM_CHECKIN_REMINDER"), notice(event_type="OFFER_READY"),
    ])
    db.commit()
    assert len(db.scalars(select(Notification)).all()) == 5


@pytest.mark.parametrize("changes,constraint", [
    ({"user_id": 0}, "ck_notifications_positive_ids"),
    ({"event_id": -1}, "ck_notifications_positive_ids"),
    ({"event_type": "EMAIL"}, "ck_notifications_event_type"),
    ({"payload": []}, "ck_notifications_payload"),
    ({"payload": None}, "ck_notifications_payload"),
    ({"created_at": CREATED, "read_at": CREATED - timedelta(seconds=1)},
     "ck_notifications_read_time"),
])
def test_invalid_notification_is_rejected(db, changes, constraint):
    db.add(notice(**changes))
    with pytest.raises(IntegrityError, match=constraint):
        db.commit()
    db.rollback()


def test_read_timestamp_persists(db):
    from app.models import Notification

    saved = notice(created_at=CREATED)
    db.add(saved)
    db.commit()
    saved.read_at = CREATED + timedelta(minutes=1)
    db.commit()
    with Session(db.get_bind()) as restarted:
        assert restarted.get(Notification, saved.id).read_at == CREATED + timedelta(minutes=1)


def test_migration_roundtrip_preserves_bookings_and_matches_model(storage):
    from app.core.db import Base

    engine, migrate = storage
    migrate("downgrade", "0003_protected_queue_storage")
    with engine.connect() as connection:
        assert "notifications" not in inspect(connection).get_table_names()
        assert connection.scalar(text("SELECT count(*) FROM reservations")) == 1
    migrate("upgrade", "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM reservations")) == 1
        context = MigrationContext.configure(connection, opts={
            "include_object": lambda obj, name, kind, reflected, other: (
                name == "notifications" if kind == "table" else True
            ),
            "compare_type": True,
            "compare_server_default": True,
        })
        assert compare_metadata(context, Base.metadata) == []
