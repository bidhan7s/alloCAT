"""Real storage with bounded HTTP adapters: retries must preserve ownership."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.models import Notification, Offer, QueueProcessingOperation, QueueSelectionAttempt, Reservation, ResourceAllocation
from app.modules.notifications.processing import run_offer_notification_pass
from app.modules.reservations import queue_processing as processing
from app.modules.reservations.offer_eligibility import has_offer_capacity
from app.modules.reservations.queue_release import protect_released_capacity

NOW = datetime(2030, 1, 5, 14, tzinfo=UTC)
START = NOW + timedelta(days=1)
END = START + timedelta(hours=1)


@pytest.fixture(scope="module")
def engine():
    url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL for real PostgreSQL checks")
    admin = create_engine(url)
    schema = f"test_processing_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = make_url(url).update_query_dict({
        "options": f"-csearch_path={schema},public -cstatement_timeout=10000",
    })
    db_engine = create_engine(isolated)
    try:
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(root / "alembic.ini"), "upgrade", "head"],
            cwd=root, env={**os.environ, "DATABASE_URL": isolated.render_as_string(hide_password=False)},
            capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        yield db_engine
    finally:
        db_engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def context(engine, request):
    release_at = getattr(request, "param", NOW)
    late_release = release_at >= START
    with engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE notifications, offers, queue_selection_attempts, queue_processing_operations, "
            "check_ins, resource_allocations, reservations RESTART IDENTITY"
        ))
    factory = sessionmaker(engine, autoflush=False)
    with factory() as db:
        source = Reservation(
            user_id=9, resource_id=12, start_time=START, end_time=END,
            status="NO_SHOW" if late_release else "CANCELLED",
            cancelled_at=None if late_release else release_at,
            no_show_at=release_at if late_release else None, released_at=release_at,
        )
        source.allocation = ResourceAllocation(
            resource_id=12, start_time=START, end_time=END, released_at=release_at,
        )
        db.add(source)
        db.flush()
        operation = protect_released_capacity(
            db, source, release_at, reason="NO_SHOW" if late_release else "CANCELLATION",
        )
        db.commit()
        operation_id = operation.id
    state = SimpleNamespace(
        factory=factory, operation_id=operation_id, now=release_at, candidates=[(42, 7)],
        selections={}, acknowledgments={}, calls=[], hooks={}, account_status="ACTIVE",
        account_role="student", resource_status="ACTIVE", check_no_lock=True,
    )
    settings = Settings(
        _env_file=None, database_url="postgresql+psycopg://unused@localhost/unused",
        backend_internal_token="backend-test-" + "a" * 32,
        waitlist_internal_token="waitlist-test-" + "b" * 32,
    )

    def handler(request):
        # Every call must happen after the transaction persisting its request ended.
        # A separate connection can take the workflow lock immediately.
        if state.check_no_lock:
            with factory() as db, db.begin():
                db.execute(text("SELECT id FROM queue_processing_operations WHERE id=:id FOR UPDATE NOWAIT"),
                           {"id": operation_id})
        path = request.url.path
        body = json.loads(request.content) if request.content else {}
        state.calls.append((path, body))
        if path in state.hooks:
            response = state.hooks[path](request, body)
            if response is not None:
                return response
        if path.endswith("/select"):
            key = body["operationId"]
            if key not in state.selections:
                state.selections[key] = next(({
                    "id": str(entry), "userId": str(user), "resourceId": "12",
                    "desiredStart": START.isoformat(), "desiredEnd": END.isoformat(),
                } for entry, user in state.candidates if str(entry) not in body["excludedEntryIds"]), None)
            return httpx.Response(200, json={"operationId": key, "entry": state.selections[key]})
        if path.endswith("/acknowledge"):
            state.acknowledgments[body["operationId"]] = body
            return httpx.Response(200, json={**body, "status": "OFFERED"})
        if "/users/" in path:
            return httpx.Response(200, json={
                "id": path.rsplit("/", 1)[1], "role": state.account_role, "status": state.account_status,
            })
        return httpx.Response(200, json={"id": "12", "status": state.resource_status, "kind": "ROOM"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state.client, state.settings = client, settings
        yield state


def run(context, *, cap_checker=has_offer_capacity):
    processing.process_queue_operation(
        context.operation_id, context.factory, context.client, context.settings,
        cap_checker=cap_checker, clock=lambda: context.now,
    )


def snapshot(context):
    with context.factory() as db:
        operation = db.get(QueueProcessingOperation, context.operation_id)
        attempts = list(db.scalars(select(QueueSelectionAttempt).order_by(QueueSelectionAttempt.attempt_number)))
        offers = list(db.scalars(select(Offer).order_by(Offer.id)))
        holds = list(db.scalars(select(ResourceAllocation).where(ResourceAllocation.released_at.is_(None))))
        db.expunge_all()
        return operation, attempts, offers, holds


def seed_counted(context, count, *, status="CONFIRMED", end=END):
    with context.factory() as db:
        for i in range(count):
            row = Reservation(user_id=7, resource_id=100 + i, start_time=end - timedelta(hours=1),
                              end_time=end, status=status)
            row.allocation = ResourceAllocation(resource_id=100 + i, start_time=row.start_time, end_time=end)
            db.add(row)
        db.commit()


def test_pending_readiness_and_replays_preserve_one_offer_and_expiry(context):
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "COMPLETED"
    assert [a.status for a in attempts] == ["ACKNOWLEDGED"]
    assert len(offers) == len(holds) == 1
    offer = offers[0]
    assert (offer.status, offer.ready_at, offer.expires_at) == ("PENDING", NOW, NOW + timedelta(minutes=5))
    assert holds[0].offer_id == offer.id and holds[0].queue_operation_id is None
    calls = len(context.calls)
    context.now += timedelta(minutes=1)
    run(context)
    assert len(context.calls) == calls
    assert snapshot(context)[2][0].expires_at == offer.expires_at


def test_real_cap_skips_candidate_and_preserves_original_request(context):
    seed_counted(context, 2)
    context.candidates.append((43, 8))
    run(context)
    _, attempts, offers, _ = snapshot(context)
    assert [a.status for a in attempts] == ["SKIPPED", "ACKNOWLEDGED"]
    assert attempts[0].result_code == "CAP_REACHED"
    assert attempts[0].excluded_entry_ids == []
    assert attempts[1].excluded_entry_ids == [42]
    assert attempts[0].operation_id != attempts[1].operation_id
    assert offers[0].user_id == 8


@pytest.mark.parametrize("status,end,counted", [
    ("CONFIRMED", NOW + timedelta(microseconds=1), True),
    ("ACTIVE", NOW + timedelta(seconds=1), True),
    ("CONFIRMED", NOW, False),
    ("ACTIVE", NOW - timedelta(microseconds=1), False),
    ("AWAITING_CHECKIN", END, False),
])
def test_offer_count_matches_guard_boundaries_without_locking(context, status, end, counted):
    seed_counted(context, 2, status=status, end=end)
    with context.factory() as db:
        assert has_offer_capacity(db, 7, NOW) is not counted
        assert db.execute(text("SELECT count(*) FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'")).scalar() == 0


def test_offering_does_not_reserve_an_account_place(context):
    seed_counted(context, 1)
    run(context)
    with context.factory() as db:
        assert has_offer_capacity(db, 7, NOW)


def test_later_direct_booking_uses_last_place_and_claim_guard_rejects(context):
    from app.modules.reservations import account_limit, service
    from app.modules.reservations.schemas import ReservationCreateBody

    seed_counted(context, 1)
    run(context)
    with patch.object(service, "datetime") as booking_clock, patch.object(account_limit, "datetime") as cap_clock:
        booking_clock.now.return_value = cap_clock.now.return_value = NOW
        with context.factory() as db:
            service.create_reservation(
                db, 7, ReservationCreateBody(resourceId=101, startTime=START, endTime=END),
                get_resource=lambda rid: service.BookingResource(id=rid, status="ACTIVE", kind="ROOM"),
                settings=context.settings,
            )
            with pytest.raises(HTTPException) as error:
                account_limit.enforce_account_reservation_limit(db, 7)
            assert error.value.detail["code"] == "RESERVATION_LIMIT_REACHED"
            db.rollback()
    _, _, offers, holds = snapshot(context)
    assert offers[0].status == "PENDING"
    assert sum(hold.offer_id == offers[0].id for hold in holds) == 1


def test_cap_query_failure_preserves_selected_attempt_and_hold(context):
    checker = Mock(side_effect=RuntimeError("database temporarily unavailable"))
    with pytest.raises(RuntimeError):
        run(context, cap_checker=checker)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "PROCESSING"
    assert attempts[0].status == "SELECTED"
    assert offers == [] and holds[0].queue_operation_id == operation.id
    run(context)
    assert snapshot(context)[2][0].status == "PENDING"


def test_time_is_rechecked_after_capacity_read(context):
    def slow_read(db, user_id, now):
        context.now = END
        return True
    run(context, cap_checker=slow_read)
    operation, _, offers, holds = snapshot(context)
    assert operation.close_reason == "INTERVAL_ENDED"
    assert not offers and not holds


def test_empty_result_releases_protection(context):
    context.candidates = []
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert (operation.status, operation.close_reason) == ("CLOSED", "QUEUE_EXHAUSTED")
    assert attempts[0].status == "EMPTY"
    assert not offers and not holds


@pytest.mark.parametrize("path", ["/api/v1/internal/waitlists/select", "/api/v1/internal/users/7"])
def test_dependency_outage_is_neither_skip_nor_empty(context, path):
    context.hooks[path] = lambda request, body: httpx.Response(503, json={})
    with pytest.raises(HTTPException) as error:
        run(context)
    assert error.value.status_code == 503
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "PROCESSING"
    assert attempts[0].status in ("PREPARED", "SELECTED")
    assert not offers and len(holds) == 1
    context.hooks.clear()
    run(context)
    assert len(snapshot(context)[2]) == 1


def test_lost_selection_response_reuses_durable_uuid(context):
    path = "/api/v1/internal/waitlists/select"
    def lose_response(request, body):
        context.hooks.clear()
        raise httpx.ReadTimeout("lost response", request=request)
    context.hooks[path] = lose_response
    with pytest.raises(HTTPException):
        run(context)
    attempt = snapshot(context)[1][0]
    run(context)
    requests = [body for path, body in context.calls if path.endswith("/select")]
    assert requests[0] == requests[1]
    assert requests[0]["operationId"] == str(attempt.operation_id)


def test_crash_after_remote_ack_replays_same_offer_and_request(context):
    original = processing._ready
    with patch.object(processing, "_ready", side_effect=RuntimeError("crash before local commit")):
        with pytest.raises(RuntimeError):
            run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "AWAITING_ACK" and attempts[0].status == "OFFER_SAVED"
    assert offers[0].status == "AWAITING_ACK" and offers[0].ready_at is None
    assert holds[0].offer_id == offers[0].id
    with patch.object(processing, "_ready", wraps=original):
        context.now += timedelta(seconds=10)
        run(context)
    acknowledgments = [body for path, body in context.calls if path.endswith("/acknowledge")]
    assert acknowledgments[0] == acknowledgments[1]
    assert snapshot(context)[2][0].ready_at == context.now


def test_lost_ack_response_reuses_remote_binding(context):
    def lose_response(request, body):
        context.acknowledgments[body["operationId"]] = body
        context.hooks.clear()
        raise httpx.ReadTimeout("lost acknowledgment", request=request)
    context.hooks["/api/v1/internal/waitlists/acknowledge"] = lose_response
    with pytest.raises(HTTPException):
        run(context)
    _, _, offers, holds = snapshot(context)
    assert offers[0].status == "AWAITING_ACK" and offers[0].ready_at is None
    assert holds[0].offer_id == offers[0].id
    run(context)
    requests = [body for path, body in context.calls if path.endswith("/acknowledge")]
    assert requests[0] == requests[1]
    assert len(snapshot(context)[2]) == 1


def test_suspended_candidate_is_skipped_without_changing_queue_history(context):
    context.account_status = "SUSPENDED"
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert [a.status for a in attempts] == ["SKIPPED", "EMPTY"]
    assert attempts[0].result_code == "ACCOUNT_INELIGIBLE"
    assert context.candidates == [(42, 7)]
    assert operation.close_reason == "QUEUE_EXHAUSTED" and not offers and not holds


def test_inactive_resource_closes_workflow_instead_of_skipping_every_candidate(context):
    context.resource_status = "MAINTENANCE"
    run(context)
    operation, _, offers, holds = snapshot(context)
    assert operation.close_reason == "RESOURCE_INELIGIBLE"
    assert not offers and not holds


def test_configured_offer_ttl_is_stored_once(context):
    context.settings.reservation_offer_ttl_minutes = 2
    run(context)
    assert snapshot(context)[2][0].expires_at == NOW + timedelta(minutes=2)


@pytest.mark.parametrize("remaining,reason", [(timedelta(minutes=15), None),
    (timedelta(minutes=15) - timedelta(microseconds=1), "INSUFFICIENT_TIME"),
    (timedelta(), "INTERVAL_ENDED")])
def test_time_cleanup_precedes_remote_calls(context, remaining, reason):
    context.now = END - remaining
    run(context)
    operation, _, offers, holds = snapshot(context)
    if reason:
        assert operation.close_reason == reason and not context.calls and not holds
    else:
        assert offers[0].status == "PENDING" and len(holds) == 1


def test_stale_selection_cannot_revive_closed_operation(context):
    path = "/api/v1/internal/waitlists/select"
    def close_during_request(request, body):
        context.now = END
        processing.cleanup_operation(context.operation_id, context.factory, lambda: context.now)
    context.hooks[path] = close_during_request
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "CLOSED" and attempts[0].status == "CLOSED"
    assert not offers and not holds


def test_late_ack_after_cleanup_records_history_without_readiness(context):
    path = "/api/v1/internal/waitlists/acknowledge"
    def close_during_request(request, body):
        context.now = END
        processing.cleanup_operation(context.operation_id, context.factory, lambda: context.now)
    context.hooks[path] = close_during_request
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "CLOSED" and attempts[0].reconciliation_status == "REQUIRED"
    assert offers[0].status == "INVALIDATED" and offers[0].acknowledged_at == END
    assert offers[0].ready_at is None and not holds


@pytest.mark.parametrize("code,blocked", [("WAITLIST_ENTRY_NOT_ACTIVE", False), ("OPERATION_CONFLICT", True)])
def test_ack_conflict_restores_protection_without_booking_gap(context, code, blocked):
    context.candidates.append((43, 8))
    def reject_first(request, body):
        if body["entryId"] == "42":
            return httpx.Response(409, json={"detail": {"code": code}})
    context.hooks["/api/v1/internal/waitlists/acknowledge"] = reject_first
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert offers[0].status == "INVALIDATED"
    assert attempts[0].status == "CONFLICT"
    if blocked:
        assert attempts[0].reconciliation_status == "REQUIRED"
        assert operation.status == "PROCESSING" and holds[0].queue_operation_id == operation.id
        assert len(offers) == 1
    else:
        assert offers[1].status == "PENDING" and offers[1].user_id == 8
        assert holds[0].offer_id == offers[1].id


def test_unknown_selection_conflict_blocks_without_guessing_entry(context):
    context.hooks["/api/v1/internal/waitlists/select"] = lambda request, body: httpx.Response(
        409, json={"detail": {"code": "WAITLIST_ENTRY_NOT_ACTIVE"}},
    )
    run(context)
    _, attempts, offers, holds = snapshot(context)
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert attempts[0].selected_entry_id is None and not offers and len(holds) == 1


def test_cleanup_releases_restored_processing_hold_after_binding_conflict(context):
    context.hooks["/api/v1/internal/waitlists/acknowledge"] = lambda request, body: httpx.Response(
        409, json={"detail": {"code": "OPERATION_CONFLICT"}},
    )
    run(context)
    _, _, offers, holds = snapshot(context)
    original_closure = offers[0].closed_at
    assert holds[0].queue_operation_id == context.operation_id
    context.now = END
    processing.cleanup_operation(context.operation_id, context.factory, lambda: context.now)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.close_reason == "INTERVAL_ENDED" and not holds
    assert offers[0].close_reason == "OPERATION_CONFLICT"
    assert offers[0].closed_at == original_closure
    assert attempts[0].reconciliation_status == "REQUIRED"


def test_two_workers_share_attempt_and_create_one_offer(context):
    context.check_no_lock = False
    barrier = Barrier(2)
    def synchronize(request, body):
        barrier.wait(timeout=10)
    context.hooks["/api/v1/internal/waitlists/select"] = synchronize
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, context) for _ in range(2)]
        for future in futures:
            future.result(timeout=20)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "COMPLETED"
    assert len(attempts) == len(offers) == len(holds) == 1


def test_failed_offer_commit_preserves_processing_hold(context):
    original = processing._hold
    def fail_after_offer(db, operation, offer):
        if offer is None:
            raise RuntimeError("injected transfer failure")
        return original(db, operation, offer)
    with patch.object(processing, "_hold", side_effect=fail_after_offer):
        with pytest.raises(RuntimeError):
            run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "PROCESSING" and attempts[0].status == "SELECTED"
    assert not offers and holds[0].queue_operation_id == operation.id


def test_direct_booking_cannot_take_processing_or_pending_capacity(context):
    for pending in (False, True):
        if pending:
            run(context)
        with context.factory() as db:
            reservation = Reservation(user_id=8, resource_id=12, start_time=START, end_time=END)
            reservation.allocation = ResourceAllocation(resource_id=12, start_time=START, end_time=END)
            db.add(reservation)
            with pytest.raises(IntegrityError):
                db.commit()


def test_pass_cleans_all_intervals_before_network_failure(context):
    context.now = END
    processing.run_queue_pass(context.factory, context.client, context.settings,
                              cap_checker=has_offer_capacity, clock=lambda: context.now)
    assert not context.calls and not snapshot(context)[3]


def test_requires_explicit_capacity_checker():
    with pytest.raises(RuntimeError, match="explicit"):
        processing.run_queue_pass(Mock(), Mock(), Mock(), cap_checker=None)


@pytest.mark.parametrize("remaining,reason", [
    (timedelta(minutes=15), None),
    (timedelta(minutes=15) - timedelta(microseconds=1), "INSUFFICIENT_TIME"),
    (timedelta(), "INTERVAL_ENDED"),
])
def test_cleanup_time_policy_without_remote_dependencies(remaining, reason):
    operation = QueueProcessingOperation(queue_start=START, queue_end=END)
    assert processing._time_reason(operation, END - remaining) == reason


@pytest.mark.parametrize("context", [START + timedelta(minutes=15)], indirect=True)
def test_offer_notice_uses_committed_readiness_and_actual_interval_once(context):
    run(context)
    offer = snapshot(context)[2][0]
    for expected in (1, 0):
        assert run_offer_notification_pass(context.factory, clock=lambda: context.now) == expected
    with context.factory() as db:
        notice = db.scalar(select(Notification))
        assert (notice.user_id, notice.event_type, notice.event_id) == (7, "OFFER_READY", offer.id)
        assert notice.payload == {
            "offerId": str(offer.id), "resourceId": "12",
            "startTime": offer.start_time.isoformat(), "endTime": END.isoformat(),
            "expiresAt": offer.expires_at.isoformat(),
        }
        assert offer.start_time != offer.queue_start


def test_awaiting_ack_creates_no_notice_and_later_recovers(context):
    with patch.object(processing, "acknowledge_queue_offer", side_effect=RuntimeError("offline")):
        with pytest.raises(RuntimeError):
            run(context)
    assert snapshot(context)[2][0].ready_at is None
    assert run_offer_notification_pass(context.factory, clock=lambda: context.now) == 0
    run(context)
    assert run_offer_notification_pass(context.factory, clock=lambda: context.now) == 1


@pytest.mark.parametrize("elapsed,expected", [
    (timedelta(minutes=45), 1),
    (timedelta(minutes=45, microseconds=1), 0),
    (timedelta(hours=1), 0),
])
def test_offer_notice_requires_useful_remaining_time(context, elapsed, expected):
    context.now = START
    context.settings.reservation_offer_ttl_minutes = 60
    run(context)
    assert run_offer_notification_pass(context.factory, clock=lambda: START + elapsed) == expected


def test_offer_notice_rechecks_expiry_after_candidate_query(context):
    run(context)
    times = iter((NOW, NOW + timedelta(minutes=5)))
    assert run_offer_notification_pass(context.factory, clock=lambda: next(times)) == 0
    with context.factory() as db:
        assert db.scalar(select(Notification)) is None


def test_declined_offer_creates_no_delayed_notice(context):
    run(context)
    with context.factory() as db, db.begin():
        offer = db.scalar(select(Offer))
        offer.status, offer.closed_at, offer.close_reason = "DECLINED", NOW, "RECIPIENT_DECLINED"
        db.scalar(select(ResourceAllocation).where(
            ResourceAllocation.offer_id == offer.id
        )).released_at = NOW
    assert run_offer_notification_pass(context.factory, clock=lambda: NOW) == 0


def test_offer_notice_failure_does_not_undo_readiness_and_retries(context):
    run(context)
    with patch("app.modules.notifications.processing.insert", side_effect=RuntimeError("unavailable")):
        assert run_offer_notification_pass(context.factory, clock=lambda: NOW) == 0
    offer = snapshot(context)[2][0]
    assert (offer.status, offer.ready_at) == ("PENDING", NOW)
    assert run_offer_notification_pass(context.factory, clock=lambda: NOW) == 1


def test_concurrent_offer_notice_passes_create_one_notice(context):
    run(context)
    barrier = Barrier(2)

    def notify():
        barrier.wait(timeout=5)
        return run_offer_notification_pass(context.factory, clock=lambda: NOW)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: notify(), range(2)))
    assert sum(results) == 1
    with context.factory() as db:
        assert len(list(db.scalars(select(Notification)))) == 1
