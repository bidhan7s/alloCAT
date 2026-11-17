"""Booking confirmation recovery against real PostgreSQL transactions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import sessionmaker

from app.models import Notification, Reservation, ResourceAllocation
from app.modules.notifications.processing import run_booking_notification_pass

NOW = datetime(2030, 1, 5, 14, tzinfo=UTC)
START = NOW + timedelta(days=1)
END = START + timedelta(hours=1)


@pytest.fixture
def bookings(notification_storage):
    engine, _ = notification_storage
    with engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE notifications, offers, queue_selection_attempts, queue_processing_operations, "
            "check_ins, resource_allocations, reservations RESTART IDENTITY"
        ))
    return sessionmaker(engine)


def book(factory, *, resource_id=1):
    """Seed pending work; actual booking creation is covered in test_service.py."""
    with factory() as db:
        reservation = Reservation(
            user_id=7, resource_id=resource_id, start_time=START, end_time=END,
            booking_notification_pending=True,
        )
        reservation.allocation = ResourceAllocation(
            resource_id=resource_id, start_time=START, end_time=END,
        )
        db.add(reservation)
        db.commit()
        return reservation.id


def test_pending_booking_creates_one_confirmation(bookings):
    reservation_id = book(bookings)
    with bookings() as db:
        assert db.get(Reservation, reservation_id).booking_notification_pending is True
        assert db.scalar(select(func.count()).select_from(ResourceAllocation)) == 1
        assert db.scalar(select(func.count()).select_from(Notification)) == 0

    assert run_booking_notification_pass(bookings) == 1
    with bookings() as db:
        notice = db.scalar(select(Notification))
        assert (notice.user_id, notice.event_type, notice.event_id) == (7, "BOOKING_CONFIRMED", reservation_id)
        assert notice.payload == {
            "reservationId": str(reservation_id), "resourceId": "1",
            "startTime": START.isoformat(), "endTime": END.isoformat(),
        }
        assert db.get(Reservation, reservation_id).booking_notification_pending is False
    assert run_booking_notification_pass(bookings) == 0


def test_failure_after_insert_rolls_back_notice_and_pending_flag_then_recovers(bookings):
    first = book(bookings)
    second = book(bookings, resource_id=2)
    engine = bookings.kw["bind"]
    failed = False

    def crash_after_insert(connection, cursor, statement, parameters, context, executemany):
        nonlocal failed
        if statement.startswith("INSERT INTO notifications") and not failed:
            failed = True
            raise RuntimeError("simulated crash after insert")

    event.listen(engine, "after_cursor_execute", crash_after_insert)
    try:
        assert run_booking_notification_pass(bookings, clock=lambda: NOW) == 1
    finally:
        event.remove(engine, "after_cursor_execute", crash_after_insert)
    with bookings() as db:
        assert db.get(Reservation, first).booking_notification_pending is True
        assert db.get(Reservation, second).booking_notification_pending is False
        assert db.scalar(select(func.count()).select_from(Notification)) == 1
        assert db.scalar(select(func.count()).select_from(Reservation)) == 2
    assert run_booking_notification_pass(bookings, clock=lambda: NOW + timedelta(seconds=60)) == 1
    with bookings() as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 2


def test_failing_first_booking_does_not_starve_next_batch_and_retries_when_due(bookings):
    first = book(bookings)
    second = book(bookings, resource_id=2)
    engine = bookings.kw["bind"]
    attempts = 0

    def fail_first(connection, cursor, statement, parameters, context, executemany):
        nonlocal attempts
        if statement.startswith("INSERT INTO notifications") and parameters["event_id"] == first:
            attempts += 1
            raise RuntimeError("persistent first-booking failure")

    event.listen(engine, "after_cursor_execute", fail_first)
    try:
        assert run_booking_notification_pass(bookings, batch_size=1, clock=lambda: NOW) == 0
        with bookings() as db:
            assert db.get(Reservation, first).booking_notification_retry_at == NOW + timedelta(seconds=60)
            assert db.scalar(select(func.count()).select_from(Notification)) == 0
        # New sessions/passes must honor the persisted backoff, even with one slot.
        for seconds, expected in ((1, 1), (30, 0), (59, 0), (60, 0), (61, 0)):
            assert run_booking_notification_pass(
                bookings, batch_size=1, clock=lambda: NOW + timedelta(seconds=seconds),
            ) == expected
        assert attempts == 2
        with bookings() as db:
            assert db.get(Reservation, second).booking_notification_pending is False
            assert db.get(Reservation, first).booking_notification_pending is True
            assert db.scalar(select(Notification.event_id)) == second
    finally:
        event.remove(engine, "after_cursor_execute", fail_first)

    assert run_booking_notification_pass(
        bookings, batch_size=1, clock=lambda: NOW + timedelta(seconds=120),
    ) == 1
    assert run_booking_notification_pass(bookings, clock=lambda: NOW + timedelta(seconds=120)) == 0
    with bookings() as db:
        assert db.get(Reservation, first).booking_notification_retry_at is None
        assert db.scalar(select(func.count()).select_from(Notification)) == 2


def test_retry_migration_roundtrip_preserves_pending_bookings(bookings, notification_storage):
    reservation_id = book(bookings)
    engine, migrate = notification_storage
    migrate("downgrade", "0005_booking_notification_work")
    try:
        with engine.connect() as connection:
            assert connection.scalar(text(
                "SELECT booking_notification_pending FROM reservations WHERE id = :id"
            ), {"id": reservation_id}) is True
    finally:
        migrate("upgrade", "head")
    with bookings() as db:
        reservation = db.get(Reservation, reservation_id)
        assert reservation.booking_notification_pending is True
        assert reservation.booking_notification_retry_at is None
    assert run_booking_notification_pass(bookings) == 1


def test_existing_notice_is_kept_and_pending_retry_is_completed(bookings):
    reservation_id = book(bookings)
    with bookings() as db:
        db.add(Notification(
            user_id=7, event_type="BOOKING_CONFIRMED", event_id=reservation_id,
            payload={"original": True},
        ))
        db.commit()
    assert run_booking_notification_pass(bookings) == 1
    with bookings() as db:
        assert db.scalar(select(Notification)).payload == {"original": True}
        assert db.get(Reservation, reservation_id).booking_notification_pending is False


def test_batch_limit_leaves_remaining_work_for_next_poll(bookings):
    book(bookings)
    book(bookings, resource_id=2)
    assert run_booking_notification_pass(bookings, batch_size=1) == 1
    with bookings() as db:
        assert db.scalar(select(func.count()).select_from(Reservation).where(
            Reservation.booking_notification_pending.is_(True)
        )) == 1
    assert run_booking_notification_pass(bookings, batch_size=1) == 1


def test_locked_booking_is_skipped_then_recovered(bookings):
    reservation_id = book(bookings)
    with bookings() as locking:
        locking.scalar(select(Reservation).where(Reservation.id == reservation_id).with_for_update())
        assert run_booking_notification_pass(bookings) == 0
    assert run_booking_notification_pass(bookings) == 1


def test_concurrent_passes_create_one_notification(bookings):
    book(bookings)
    barrier = Barrier(2)

    def process():
        barrier.wait(timeout=5)
        return run_booking_notification_pass(bookings)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: process(), range(2)))
    assert sum(results) == 1
    with bookings() as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 1
