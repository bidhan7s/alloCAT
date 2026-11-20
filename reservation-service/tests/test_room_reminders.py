"""Reminder recovery and check-in races against isolated PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text
from sqlalchemy.orm import sessionmaker

from app.models import Notification, Reservation, ResourceAllocation
from app.modules.notifications import reminders
from app.modules.notifications.service import list_notifications, mark_notification_read
from app.modules.reservations.service import BookingResource, check_in_reservation

START = datetime.now(UTC) - timedelta(minutes=1)
DEADLINE = START + timedelta(minutes=15)


@pytest.fixture
def room(notification_storage):
    engine, _ = notification_storage
    with engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE notifications, offers, queue_selection_attempts, queue_processing_operations, "
            "check_ins, resource_allocations, reservations RESTART IDENTITY"
        ))
    factory = sessionmaker(engine)
    with factory() as db:
        row = Reservation(user_id=7, resource_id=77, start_time=START,
                          end_time=START + timedelta(hours=1), checkin_deadline=DEADLINE)
        row.allocation = ResourceAllocation(resource_id=77, start_time=row.start_time, end_time=row.end_time)
        db.add(row)
        db.commit()
        return factory, row.id


def check_in(factory, reservation_id, lookup=None):
    with factory() as db:
        return check_in_reservation(
            db, 7, reservation_id, "room:77",
            get_resource=lookup or (lambda _: BookingResource(id=77, status="ACTIVE", kind="ROOM")),
        )


def test_reminder_payload_and_repeated_passes(room):
    factory, reservation_id = room
    assert reminders.run_room_reminder_pass(factory) == 1
    assert reminders.run_room_reminder_pass(factory) == 0
    with factory() as db:
        notice = db.scalar(select(Notification))
        assert (notice.user_id, notice.event_id, notice.event_type) == (7, reservation_id, "ROOM_CHECKIN_REMINDER")
        assert notice.payload == {
            "reservationId": str(reservation_id), "resourceId": "77",
            "startTime": START.isoformat(), "checkinDeadline": DEADLINE.isoformat(),
        }
        result = list_notifications(db, 7, limit=20, offset=0)
        assert len(result.items) == 1 and result.has_unread is True
        assert mark_notification_read(db, 7, notice.id).read_at is not None


@pytest.mark.parametrize("status", ["CANCELLED", "NO_SHOW", "EXPIRED"])
def test_terminal_bookings_are_suppressed(room, status):
    factory, reservation_id = room
    with factory() as db, db.begin():
        row = db.get(Reservation, reservation_id)
        row.status, row.released_at = status, START
        row.cancelled_at = START if status == "CANCELLED" else None
        row.no_show_at = START if status == "NO_SHOW" else None
        row.allocation.released_at = START
    assert reminders.run_room_reminder_pass(factory) == 0


def test_checkin_finishes_between_candidate_query_and_reminder_lock(room):
    factory, reservation_id = room
    original = reminders._remind

    def checkin_first(*args):
        check_in(factory, reservation_id)
        return original(*args)

    with patch.object(reminders, "_remind", side_effect=checkin_first):
        assert reminders.run_room_reminder_pass(factory) == 0
    with factory() as db:
        assert db.scalar(select(Notification)) is None


def test_reminder_saved_first_is_hidden_after_checkin(room):
    factory, reservation_id = room
    assert reminders.run_room_reminder_pass(factory) == 1
    check_in(factory, reservation_id)
    with factory() as db:
        notice = db.scalar(select(Notification))
        assert notice is not None  # Retain history without showing stale instructions.
        assert list_notifications(db, 7, limit=20, offset=0).items == []
        with pytest.raises(HTTPException) as error:
            mark_notification_read(db, 7, notice.id)
        assert error.value.status_code == 404


def test_deadline_is_rechecked_after_candidate_query(room):
    factory, _ = room
    times = iter((START, DEADLINE))
    assert reminders.run_room_reminder_pass(factory, clock=lambda: next(times)) == 0


def test_stored_reminder_is_hidden_at_deadline(room, monkeypatch):
    from app.modules.notifications import service
    from app.modules.notifications.reminder_policy import reminder_is_visible

    factory, _ = room
    assert reminders.run_room_reminder_pass(factory) == 1
    monkeypatch.setattr(service, "reminder_is_visible", lambda _: reminder_is_visible(DEADLINE))
    with factory() as db:
        result = list_notifications(db, 7, limit=1, offset=0)
        assert result.items == [] and result.has_unread is False
        assert db.scalar(select(Notification)) is not None


def test_failed_insert_recovers_without_duplicates(room):
    factory, _ = room
    engine = factory.kw["bind"]

    def crash(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO notifications"):
            raise RuntimeError("simulated crash")

    event.listen(engine, "after_cursor_execute", crash)
    try:
        assert reminders.run_room_reminder_pass(factory) == 0
    finally:
        event.remove(engine, "after_cursor_execute", crash)
    with factory() as db:
        assert db.scalar(select(Notification)) is None
    assert reminders.run_room_reminder_pass(factory) == 1


def test_two_workers_create_one_reminder(room):
    factory, _ = room
    barrier = Barrier(2)

    def process():
        barrier.wait(timeout=5)
        return reminders.run_room_reminder_pass(factory)

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sum(executor.map(lambda _: process(), range(2))) == 1


def test_checkin_lock_blocks_outdated_reminder_creation(room):
    factory, reservation_id = room
    locked, release = Event(), Event()

    def slow_lookup(_):
        locked.set()  # Check-in already holds the reservation lock here.
        assert release.wait(timeout=5)
        return BookingResource(id=77, status="ACTIVE", kind="ROOM")

    with ThreadPoolExecutor(max_workers=1) as executor:
        checking_in = executor.submit(check_in, factory, reservation_id, slow_lookup)
        try:
            assert locked.wait(timeout=5)
            assert reminders.run_room_reminder_pass(factory) == 0
        finally:
            release.set()
        assert checking_in.result(timeout=5)["status"] == "ACTIVE"
    assert reminders.run_room_reminder_pass(factory) == 0
