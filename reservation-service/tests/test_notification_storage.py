"""Notification persistence and migration checks against isolated PostgreSQL."""

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
CREATED = datetime(2030, 1, 6, 14, tzinfo=UTC)


@pytest.fixture(scope="module")
def storage():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL for notification PostgreSQL checks")
    admin = create_engine(database_url)
    schema = "test_notifications_" + uuid4().hex
    url = make_url(database_url).update_query_dict(
        {"options": f"-csearch_path={schema},public"}
    ).render_as_string(hide_password=False)
    engine = create_engine(url)

    def migrate(*args):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],
            cwd=ROOT, env={**os.environ, "DATABASE_URL": url},
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr

    try:
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        migrate("upgrade", "0003_protected_queue_storage")
        # A pre-existing booking must survive both migration directions.
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO reservations (user_id, resource_id, start_time, end_time) "
                "VALUES (7, 1, '2030-01-06 14:00:00+00', '2030-01-06 15:00:00+00')"
            ))
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time FROM reservations"
            ))
        migrate("upgrade", "head")
        yield engine, migrate
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def db(storage):
    engine, _ = storage
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE notifications RESTART IDENTITY"))
    with Session(engine) as session:
        yield session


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
