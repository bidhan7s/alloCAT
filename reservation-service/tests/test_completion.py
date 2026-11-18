"""Completion boundaries, history and competing lifecycle writes in PostgreSQL."""
# ruff: noqa: F811 -- pytest's imported PostgreSQL fixture

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app import worker
from app.models import CheckIn, QueueProcessingOperation, Reservation, ResourceAllocation
from app.modules.reservations import service
from app.modules.reservations.completion import complete_reservation, find_due_completions
from app.modules.reservations.no_show import mark_no_show
from test_queue_release import END, START
from test_queue_processing import engine as storage_engine  # noqa: F401


@pytest.fixture
def engine(storage_engine):
    with storage_engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, "
            "check_ins, resource_allocations, reservations RESTART IDENTITY"
        ))
    return storage_engine


def seed(db_engine, *, room=True, status=None, start=START, end=END):
    status = status or ("ACTIVE" if room else "CONFIRMED")
    with Session(db_engine) as db:
        row = Reservation(
            user_id=7, resource_id=12, start_time=start, end_time=end, status=status,
            checkin_deadline=start + timedelta(minutes=15) if room else None,
            completed_at=end if status == "COMPLETED" else None,
            cancelled_at=start if status == "CANCELLED" else None,
            no_show_at=start if status in ("NO_SHOW", "EXPIRED") else None,
            released_at=start if status in ("COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED") else None,
        )
        row.allocation = ResourceAllocation(
            resource_id=12, start_time=start, end_time=end, released_at=row.released_at,
        )
        db.add(row)
        db.flush()
        if room and status in ("ACTIVE", "COMPLETED"):
            db.add(CheckIn(reservation_id=row.id, checked_in_at=start, method="QR"))
        db.commit()
        return row.id


def snapshot(db_engine):
    with db_engine.connect() as connection:
        return tuple(connection.execute(select(model.__table__).order_by(model.id)).all()
                     for model in (Reservation, ResourceAllocation, CheckIn, QueueProcessingOperation))


@pytest.mark.parametrize("room", [True, False])
def test_scheduled_end_is_inclusive_and_repeat_pass_preserves_history(engine, room):
    reservation_id = seed(engine, room=room)
    before = snapshot(engine)
    with Session(engine) as db:
        assert find_due_completions(db, END - timedelta(microseconds=1)) == []
        assert not complete_reservation(db, reservation_id, END - timedelta(microseconds=1))
        assert find_due_completions(db, END) == [reservation_id]
    assert worker.run_completion_pass(END, lambda: Session(engine)) == 1
    after = snapshot(engine)
    assert worker.run_completion_pass(END + timedelta(hours=1), lambda: Session(engine)) == 0
    assert snapshot(engine) == after
    assert after[2] == before[2]  # Original successful check-in stays intact.
    with Session(engine) as db:
        row = db.get(Reservation, reservation_id)
        assert row.status == "COMPLETED" and row.completed_at == END
        assert row.released_at == row.allocation.released_at == END
        assert row.cancelled_at is None and row.no_show_at is None
        assert db.scalar(select(QueueProcessingOperation.id)) is None


@pytest.mark.parametrize("status", ["CANCELLED", "NO_SHOW", "EXPIRED", "COMPLETED", "CONFIRMED"])
def test_completion_never_rewrites_terminal_or_unchecked_room_history(engine, status):
    reservation_id = seed(engine, status=status)
    before = snapshot(engine)
    with Session(engine) as db:
        assert not complete_reservation(db, reservation_id, END + timedelta(hours=1))
    assert snapshot(engine) == before


def test_adjacent_booking_keeps_its_own_live_allocation(engine):
    first = seed(engine)
    second = seed(engine, room=False, start=END, end=END + timedelta(hours=1))
    assert worker.run_completion_pass(END, lambda: Session(engine)) == 1
    with Session(engine) as db:
        assert db.get(Reservation, first).status == "COMPLETED"
        assert db.get(Reservation, second).status == "CONFIRMED"
        assert db.get(Reservation, second).allocation.released_at is None


def test_competing_workers_complete_once_and_keep_original_checkin_replay(engine):
    reservation_id = seed(engine)
    barrier = Barrier(2)
    def run(_):
        with Session(engine) as db:
            barrier.wait(timeout=5)
            return complete_reservation(db, reservation_id, END)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, range(2))) == [False, True]
    with Session(engine) as db:
        assert not mark_no_show(db, reservation_id, END)
        result = service.check_in_reservation(
            db, 7, reservation_id, "room:12", get_resource=Mock(),
        )
        assert result["status"] == "COMPLETED"
        assert result["checkedInAt"] == START.isoformat().replace("+00:00", "Z")


def test_completion_and_cancellation_serialize_on_reservation(engine):
    reservation_id = seed(engine, room=False)
    barrier = Barrier(2)
    def complete():
        with Session(engine) as db:
            barrier.wait(timeout=5)
            return complete_reservation(db, reservation_id, END)
    def cancel():
        with Session(engine) as db, patch.object(service, "datetime") as clock:
            clock.now.return_value = START - timedelta(seconds=1)
            barrier.wait(timeout=5)
            try:
                return service.cancel_reservation(db, 7, reservation_id)["status"]
            except HTTPException as error:
                return error.detail["code"]
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(complete), pool.submit(cancel)
        completed, cancelled = a.result(timeout=10), b.result(timeout=10)
    with Session(engine) as db:
        row = db.get(Reservation, reservation_id)
        if completed:
            assert cancelled == "RESERVATION_NOT_CANCELLABLE" and row.status == "COMPLETED"
            assert row.cancelled_at is None
        else:
            assert cancelled == row.status == "CANCELLED" and row.completed_at is None
        assert row.allocation.released_at == row.released_at


def test_failed_commit_rolls_back_both_completion_and_release(engine):
    reservation_id = seed(engine)
    before = snapshot(engine)
    with Session(engine) as db:
        @event.listens_for(db, "before_commit", once=True)
        def fail(_):
            raise RuntimeError("Interrupted commit")
        with pytest.raises(RuntimeError):
            complete_reservation(db, reservation_id, END)
    assert snapshot(engine) == before
    assert worker.run_completion_pass(END, lambda: Session(engine)) == 1
