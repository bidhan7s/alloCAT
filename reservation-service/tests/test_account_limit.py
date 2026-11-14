"""SCRUM-99: real PostgreSQL account serialization and transactional boundaries.

The claim harness exercises the shared guard plus an allocation transfer. It is
not an offer endpoint: real offer ownership, expiry, and replay belong to SCRUM-88.
"""

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2030, 1, 5, 14, tzinfo=UTC)
START = NOW + timedelta(days=1)
END = START + timedelta(hours=1)


@pytest.fixture(scope="module")
def engine():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL checks")
    admin = create_engine(database_url)
    schema = f"test_account_limit_{uuid4().hex}"
    test_engine = None
    try:
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        url = make_url(database_url).update_query_dict({
            "options": f"-csearch_path={schema},public -cstatement_timeout=10000",
        })
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", "head"],
            cwd=ROOT,
            env={**os.environ, "DATABASE_URL": url.render_as_string(hide_password=False)},
            capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        test_engine = create_engine(url)
        yield test_engine
    finally:
        if test_engine is not None:
            test_engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def context(engine):
    with patch.dict(os.environ, {"DATABASE_URL": "postgresql+psycopg://unused@localhost/unused"}):
        from app.core.config import Settings
        from app.models import Reservation, ResourceAllocation
        from app.modules.reservations import account_limit, service
        from app.modules.reservations.schemas import ReservationCreateBody

    with engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, "
            "check_ins, resource_allocations, reservations"
        ))

    def book(db, user_id=7, resource_id=1, *, start=START, end=END, lookup=None):
        return service.create_reservation(
            db, user_id, ReservationCreateBody(
                resourceId=resource_id, startTime=start, endTime=end,
            ),
            get_resource=lookup or (lambda rid: service.BookingResource(
                id=rid, kind="ROOM" if rid % 2 else "EQUIPMENT", status="ACTIVE",
            )),
            settings=Settings(_env_file=None, database_url=str(engine.url)),
        )

    def seed(db, resource_id=10, *, user_id=7, status="CONFIRMED", end=END):
        reservation = Reservation(
            user_id=user_id, resource_id=resource_id, start_time=end - timedelta(hours=1),
            end_time=end, status=status,
            cancelled_at=NOW if status == "CANCELLED" else None,
            no_show_at=NOW if status == "NO_SHOW" else None,
            completed_at=NOW if status == "COMPLETED" else None,
        )
        if status in ("CONFIRMED", "AWAITING_CHECKIN", "ACTIVE"):
            reservation.allocation = ResourceAllocation(
                resource_id=resource_id, start_time=reservation.start_time, end_time=end,
            )
        db.add(reservation)
        db.commit()
        return reservation.id

    with patch.object(account_limit, "datetime") as limit_clock, \
            patch.object(service, "datetime") as booking_clock:
        limit_clock.now.return_value = NOW
        booking_clock.now.return_value = NOW
        yield SimpleNamespace(
            engine=engine, guard=account_limit.enforce_account_reservation_limit,
            book=book, seed=seed, Reservation=Reservation, Allocation=ResourceAllocation,
            clock=limit_clock,
        )


def counts(context):
    with Session(context.engine) as db:
        return (
            db.scalar(select(func.count()).select_from(context.Reservation)),
            db.scalar(select(func.count()).select_from(context.Allocation)),
        )


def test_limit_is_shared_across_resources_kinds_and_different_days(context):
    with Session(context.engine) as db:
        context.book(db, resource_id=1)
        context.book(db, resource_id=2, start=START + timedelta(days=1), end=END + timedelta(days=1))
        with pytest.raises(HTTPException) as caught:
            context.book(db, resource_id=3)
        assert caught.value.status_code == 409
        assert caught.value.detail["code"] == "RESERVATION_LIMIT_REACHED"
        assert not db.in_transaction()
    assert counts(context) == (2, 2)


@pytest.mark.parametrize("status,remaining,counted", [
    ("CONFIRMED", timedelta(days=1), True),
    ("ACTIVE", timedelta(seconds=1), True),
    ("CONFIRMED", timedelta(microseconds=1), True),
    ("CONFIRMED", timedelta(), False),
    ("ACTIVE", -timedelta(microseconds=1), False),
    ("AWAITING_CHECKIN", timedelta(days=1), False),
    ("CANCELLED", timedelta(days=1), False),
    ("COMPLETED", timedelta(days=1), False),
    ("NO_SHOW", timedelta(days=1), False),
    ("EXPIRED", timedelta(days=1), False),
])
def test_exact_status_and_end_time_counting(context, status, remaining, counted):
    with Session(context.engine) as db:
        for rid in (10, 11):
            context.seed(db, rid, status=status, end=NOW + remaining)
        if counted:
            with pytest.raises(HTTPException) as caught:
                context.book(db)
            assert caught.value.detail["code"] == "RESERVATION_LIMIT_REACHED"
        else:
            assert context.book(db)["status"] == "CONFIRMED"


def test_existing_over_limit_history_is_preserved(context):
    with Session(context.engine) as db:
        for rid in (10, 11, 12):
            context.seed(db, rid)
        with pytest.raises(HTTPException):
            context.book(db)
    assert counts(context) == (3, 3)


def test_other_accounts_do_not_use_this_accounts_capacity(context):
    with Session(context.engine) as db:
        context.seed(db, 10, user_id=8)
        context.seed(db, 11, user_id=8)
        context.book(db, user_id=7)
        context.book(db, user_id=7, resource_id=2)
    assert counts(context) == (4, 4)


def test_pending_writes_are_counted_when_guard_is_used_twice_in_one_transaction(context):
    with Session(context.engine, autoflush=False) as db:
        context.seed(db)
        context.guard(db, 7)
        reservation = context.Reservation(
            user_id=7, resource_id=2, start_time=START, end_time=END,
        )
        reservation.allocation = context.Allocation(
            resource_id=2, start_time=START, end_time=END,
        )
        db.add(reservation)
        with pytest.raises(HTTPException):
            context.guard(db, 7)
        db.rollback()
    assert counts(context) == (1, 1)


@pytest.mark.parametrize("existing,requests", [(0, 3), (1, 2)])
def test_simultaneous_direct_bookings_cannot_exceed_two(context, existing, requests):
    with Session(context.engine) as db:
        if existing:
            context.seed(db)
    barrier = Barrier(requests)

    def attempt(rid):
        def lookup(resource_id):
            barrier.wait(timeout=5)
            from app.modules.reservations.service import BookingResource
            return BookingResource(id=resource_id, kind="ROOM", status="ACTIVE")

        with Session(context.engine) as db:
            try:
                context.book(db, resource_id=rid, lookup=lookup)
                return "created"
            except HTTPException as error:
                return error.detail["code"]

    with ThreadPoolExecutor(max_workers=requests) as pool:
        futures = [pool.submit(attempt, rid) for rid in range(1, requests + 1)]
        results = [future.result(timeout=15) for future in futures]
    assert results.count("created") == 2 - existing
    assert results.count("RESERVATION_LIMIT_REACHED") == 1
    assert counts(context) == (2, 2)


def wait_until_lock_is_blocked(engine, pid):
    deadline = time.monotonic() + 5
    with engine.connect() as connection:
        while time.monotonic() < deadline:
            if connection.scalar(text(
                "SELECT EXISTS (SELECT 1 FROM pg_locks "
                "WHERE pid = :pid AND locktype = 'advisory' AND NOT granted)"
            ), {"pid": pid}):
                return
            time.sleep(0.01)
    pytest.fail("Competing transaction did not wait on the account lock")


@pytest.mark.parametrize("commit", [True, False])
def test_lock_lasts_until_transaction_end_and_waiter_sees_fresh_count(context, commit):
    ready = Event()
    worker = {}

    def competing_booking():
        with Session(context.engine) as db:
            worker["pid"] = db.scalar(text("SELECT pg_backend_pid()"))
            ready.set()
            try:
                context.book(db, resource_id=3)
                return "created"
            except HTTPException as error:
                return error.detail["code"]

    with Session(context.engine) as owner, ThreadPoolExecutor(max_workers=1) as pool:
        context.seed(owner)
        context.guard(owner, 7)
        reservation = context.Reservation(
            user_id=7, resource_id=2, start_time=START, end_time=END,
        )
        reservation.allocation = context.Allocation(
            resource_id=2, start_time=START, end_time=END,
        )
        owner.add(reservation)
        owner.flush()
        future = pool.submit(competing_booking)
        try:
            assert ready.wait(5)
            wait_until_lock_is_blocked(context.engine, worker["pid"])
            assert not future.done()
        finally:
            if commit:
                owner.commit()
            else:
                owner.rollback()
        assert future.result(timeout=15) == ("RESERVATION_LIMIT_REACHED" if commit else "created")
    assert counts(context) == (2, 2)


def test_account_lock_does_not_block_another_account(context):
    with Session(context.engine) as owner, ThreadPoolExecutor(max_workers=1) as pool:
        context.guard(owner, 7)

        def other_account():
            with Session(context.engine) as db:
                return context.book(db, user_id=8)

        try:
            assert pool.submit(other_account).result(timeout=5)["userId"] == "8"
        finally:
            owner.rollback()


def test_time_is_read_after_waiting_for_account_lock(context):
    with Session(context.engine) as db:
        context.seed(db, 10, end=NOW + timedelta(seconds=1))
        context.seed(db, 11, end=NOW + timedelta(seconds=1))
    ready = Event()
    worker = {}

    def attempt():
        with Session(context.engine) as db:
            worker["pid"] = db.scalar(text("SELECT pg_backend_pid()"))
            ready.set()
            return context.book(db)

    with Session(context.engine) as owner, ThreadPoolExecutor(max_workers=1) as pool:
        owner.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": -7})
        future = pool.submit(attempt)
        try:
            assert ready.wait(5)
            wait_until_lock_is_blocked(context.engine, worker["pid"])
            context.clock.now.return_value = NOW + timedelta(seconds=1)
        finally:
            owner.rollback()
        assert future.result(timeout=15)["status"] == "CONFIRMED"


@pytest.mark.parametrize("isolation", ["REPEATABLE READ", "AUTOCOMMIT"])
def test_unsafe_transaction_modes_are_rejected(context, isolation):
    with context.engine.connect().execution_options(isolation_level=isolation) as connection:
        with Session(connection) as db:
            with pytest.raises(RuntimeError, match="requires READ COMMITTED"):
                context.guard(db, 7)
            db.rollback()
    assert counts(context) == (0, 0)


def test_guard_accepts_full_positive_bigint_account_ids(context):
    for user_id in (1, 2147483648, 9223372036854775807):
        with Session(context.engine) as db:
            context.book(db, user_id=user_id, resource_id=user_id)
    assert counts(context) == (3, 3)


def test_cancelling_a_booking_frees_one_account_place(context):
    from app.modules.reservations.service import cancel_reservation

    with Session(context.engine) as db:
        first = context.book(db)
        context.book(db, resource_id=2)
        with pytest.raises(HTTPException):
            context.book(db, resource_id=3)
        cancel_reservation(db, 7, int(first["id"]))
        assert context.book(db, resource_id=3)["status"] == "CONFIRMED"
        assert db.get(context.Reservation, int(first["id"])).status == "CANCELLED"
    # Cancelled history, its released allocation and replacement protection survive.
    assert counts(context) == (3, 4)


def test_deadlock_retry_reacquires_guard_and_recounts_after_competing_commit(context):
    with Session(context.engine) as db:
        context.seed(db)
        real_commit, real_rollback = db.commit, db.rollback
        attempts = 0
        competed = False

        def commit_after_deadlock():
            nonlocal attempts
            attempts += 1
            db.flush()
            if attempts == 1:
                db.execute(text("""
                    DO $$ BEGIN
                        RAISE EXCEPTION 'test deadlock' USING ERRCODE = '40P01';
                    END $$;
                """))
            real_commit()

        def rollback_then_compete():
            nonlocal competed
            real_rollback()
            if not competed:
                competed = True
                with Session(context.engine) as competitor:
                    context.book(competitor, resource_id=3)

        with patch.object(db, "commit", side_effect=commit_after_deadlock), \
                patch.object(db, "rollback", side_effect=rollback_then_compete):
            with pytest.raises(HTTPException) as caught:
                context.book(db, resource_id=2)
        assert caught.value.detail["code"] == "RESERVATION_LIMIT_REACHED"
        assert attempts == 1  # The retry is rejected before it can try to commit.
        assert not db.in_transaction()
        assert db.scalar(select(func.count()).select_from(context.Reservation).where(
            context.Reservation.resource_id == 2,
        )) == 0
    assert counts(context) == (2, 2)


def add_hold(context, db):
    from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt

    source = context.Reservation(
        user_id=8, resource_id=20, start_time=START, end_time=END,
        status="CANCELLED", cancelled_at=NOW, released_at=NOW,
    )
    db.add(source)
    db.flush()
    operation = QueueProcessingOperation(
        source_reservation_id=source.id, release_reason="CANCELLATION", resource_id=20,
        queue_start=START, queue_end=END, protected_start=START, protected_end=END,
        status="COMPLETED", finished_at=NOW,
    )
    db.add(operation)
    db.flush()
    attempt = QueueSelectionAttempt(
        operation_id=uuid4(), queue_processing_id=operation.id, attempt_number=1,
        excluded_entry_ids=[], selected_entry_id=900, selected_user_id=7,
        status="ACKNOWLEDGED", finished_at=NOW,
    )
    db.add(attempt)
    db.flush()
    offer = Offer(
        selection_operation_id=attempt.operation_id, waitlist_entry_id=900, user_id=7,
        resource_id=20, queue_start=START, queue_end=END, start_time=START, end_time=END,
        status="PENDING", created_at=NOW, acknowledged_at=NOW, ready_at=NOW,
        expires_at=NOW + timedelta(minutes=5),
    )
    db.add(offer)
    db.flush()
    hold = context.Allocation(resource_id=20, start_time=START, end_time=END, offer_id=offer.id)
    db.add(hold)
    db.commit()
    return hold.id


def claim_harness(context, db, hold_id, *, barrier=None):
    from app.models import Offer

    # SCRUM-88 must use this guard before offer/allocation row locks and save
    # its real offer transition/replay result in this same transaction.
    try:
        if barrier is not None:
            barrier.wait(timeout=5)
        context.guard(db, 7)
        offer_id = db.scalar(select(context.Allocation.offer_id).where(context.Allocation.id == hold_id))
        offer = db.scalar(select(Offer).where(Offer.id == offer_id).with_for_update())
        hold = db.scalar(select(context.Allocation).where(
            context.Allocation.id == hold_id,
        ).with_for_update())
        reservation = context.Reservation(
            user_id=7, resource_id=20, start_time=START, end_time=END, offer_id=offer.id,
        )
        db.add(reservation)
        db.flush()
        hold.offer_id = None
        hold.reservation_id = reservation.id
        offer.status, offer.claimed_at = "CLAIMED", NOW
        db.commit()
        return "claimed"
    except Exception:
        db.rollback()
        raise


def test_direct_booking_and_claim_guard_compete_for_the_same_remaining_place(context):
    with Session(context.engine) as db:
        context.seed(db)
        hold_id = add_hold(context, db)
    barrier = Barrier(2)

    def direct():
        def lookup(rid):
            barrier.wait(timeout=5)
            from app.modules.reservations.service import BookingResource
            return BookingResource(id=rid, kind="ROOM", status="ACTIVE")

        with Session(context.engine) as db:
            try:
                context.book(db, lookup=lookup)
                return "booked"
            except HTTPException as error:
                return error.detail["code"]

    def claim():
        with Session(context.engine) as db:
            try:
                return claim_harness(context, db, hold_id, barrier=barrier)
            except HTTPException as error:
                return error.detail["code"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(direct), pool.submit(claim)]
        results = [future.result(timeout=15) for future in futures]
    assert results.count("RESERVATION_LIMIT_REACHED") == 1
    assert counts(context) == (3, 3 if "booked" in results else 2)
    with Session(context.engine) as db:
        hold = db.get(context.Allocation, hold_id)
        assert hold.released_at is None
        if "claimed" in results:
            assert hold.offer_id is None
            from app.models import Offer
            assert db.get(Offer, db.get(context.Reservation, hold.reservation_id).offer_id).status == "CLAIMED"
        else:
            assert hold.offer_id is not None
            assert hold.reservation_id is None


def test_cap_rejection_preserves_pending_hold(context):
    with Session(context.engine) as db:
        context.seed(db, 10)
        context.seed(db, 11)
        hold_id = add_hold(context, db)
        with pytest.raises(HTTPException):
            claim_harness(context, db, hold_id)
        assert not db.in_transaction()
        hold = db.get(context.Allocation, hold_id)
        assert hold.offer_id is not None
        assert (hold.reservation_id, hold.released_at) == (None, None)
    assert counts(context) == (3, 3)


def test_guard_does_not_commit_and_failed_write_releases_capacity(context):
    with Session(context.engine) as db:
        context.seed(db)
        context.guard(db, 7)
        db.add(context.Reservation(
            user_id=7, resource_id=2, start_time=START, end_time=END,
        ))  # Missing allocation deliberately fails the deferred integrity check.
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        context.book(db, resource_id=3)
    assert counts(context) == (2, 2)


@pytest.mark.parametrize("user_id", [0, -1, True, "7", 9223372036854775808])
def test_guard_rejects_invalid_account_ids_without_database_access(user_id):
    with patch.dict(os.environ, {"DATABASE_URL": "postgresql+psycopg://unused@localhost/unused"}):
        from app.modules.reservations.account_limit import enforce_account_reservation_limit

    db = Mock(spec=Session)
    with pytest.raises(ValueError):
        enforce_account_reservation_limit(db, user_id)
    assert not db.mock_calls
