"""Room reminder boundaries using the shared isolated PostgreSQL fixture."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Reservation, ResourceAllocation
from app.modules.notifications.reminder_policy import room_reminder_conditions

START = datetime(2030, 1, 7, 14, tzinfo=UTC)
DEADLINE = START + timedelta(minutes=15)


@pytest.fixture
def room(notification_db):
    db = notification_db
    row = Reservation(
        user_id=7, resource_id=77, start_time=START, end_time=START + timedelta(hours=1),
        checkin_deadline=DEADLINE,
    )
    row.allocation = ResourceAllocation(resource_id=77, start_time=row.start_time, end_time=row.end_time)
    db.add(row)
    db.commit()
    yield db, row
    # The fixture's historical booking is left intact for migration checks.
    db.rollback()
    db.delete(row.allocation)
    db.delete(row)
    db.commit()


@pytest.mark.parametrize("moment,eligible", [
    (START - timedelta(microseconds=1), False),
    (START, True),
    (DEADLINE - timedelta(microseconds=1), True),
    (DEADLINE, False),
    (DEADLINE + timedelta(seconds=1), False),
])
def test_exact_window_boundaries(room, moment, eligible):
    db, row = room
    found = db.scalar(select(Reservation.id).where(
        Reservation.id == row.id, *room_reminder_conditions(moment),
    ))
    assert (found is not None) is eligible


def test_equipment_has_no_room_reminder(room):
    db, row = room
    row.checkin_deadline = None
    db.commit()
    assert db.scalar(select(Reservation.id).where(
        Reservation.id == row.id, *room_reminder_conditions(START),
    )) is None
