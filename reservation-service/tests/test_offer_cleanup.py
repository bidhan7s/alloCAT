"""PostgreSQL cleanup checks for expiry, leave markers and competing claims."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select

from app.models import Offer, ResourceAllocation
from app.modules.reservations.offer_cleanup import cleanup_pending_offer, run_offer_cleanup_pass
from app.modules.reservations.queue_processing import run_queue_cleanup_pass
from test_offer_claims import claim
from test_offer_declines import decline
from test_queue_processing import END, NOW, run, snapshot
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine
EXPIRY = NOW + timedelta(minutes=5)


@pytest.fixture
def pending(context):
    run(context)
    return snapshot(context)[2][0].id


def cleanup(context, now=EXPIRY):
    return run_offer_cleanup_pass(context.factory, clock=lambda: now)


def mark_leave(context, offer_id):
    with context.factory() as db:
        db.get(Offer, offer_id).leave_requested_at = NOW
        db.commit()


def test_not_expired_then_exact_expiry_preserves_history_and_blocks_queue(context, pending):
    before = snapshot(context)
    calls = len(context.calls)
    assert cleanup(context, EXPIRY - timedelta(microseconds=1)) == 0
    assert cleanup(context) == 1
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "PROCESSING" and operation.finished_at is None
    assert attempts[0].status == "ACKNOWLEDGED"
    assert attempts[0].finished_at == before[1][0].finished_at
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert offers[0].status == "EXPIRED" and offers[0].close_reason == "TTL_ELAPSED"
    assert offers[0].closed_at == EXPIRY and offers[0].expires_at == before[2][0].expires_at
    assert holds[0].queue_operation_id == operation.id
    with context.factory() as db:
        old = db.get(ResourceAllocation, before[3][0].id)
        assert old.offer_id == pending and old.released_at == EXPIRY
    run(context)
    assert len(context.calls) == calls and len(snapshot(context)[1]) == 1
    assert cleanup(context, EXPIRY + timedelta(minutes=1)) == 0
    assert snapshot(context)[2][0].closed_at == EXPIRY


@pytest.mark.parametrize("now", [NOW, EXPIRY, END])
def test_leave_marker_wins_even_when_also_expired(context, pending, now):
    mark_leave(context, pending)
    assert cleanup(context, now) == 1
    operation, attempts, offers, holds = snapshot(context)
    assert offers[0].status == "INVALIDATED"
    assert offers[0].close_reason == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert offers[0].leave_requested_at == NOW
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert operation.status == ("CLOSED" if now == END else "PROCESSING")
    assert len(holds) == (0 if now == END else 1)


@pytest.mark.parametrize("now,reason", [
    (END - timedelta(minutes=15), None),
    (END - timedelta(minutes=15) + timedelta(microseconds=1), "INSUFFICIENT_TIME"),
    (END, "INTERVAL_ENDED"),
])
def test_time_cleanup_never_retains_useless_capacity(context, pending, now, reason):
    assert cleanup(context, now) == 1
    operation, _, offers, holds = snapshot(context)
    assert offers[0].status == "EXPIRED"
    assert operation.close_reason == reason
    assert len(holds) == (1 if reason is None else 0)


@pytest.mark.parametrize("decision", ["claim", "decline"])
def test_stale_candidate_cannot_release_an_already_decided_offer(context, pending, decision):
    (claim if decision == "claim" else decline)(context, pending)
    before = snapshot(context)
    assert cleanup_pending_offer(pending, context.factory, lambda: END) is False
    after = snapshot(context)
    assert after[2][0].status == before[2][0].status
    assert after[3][0].id == before[3][0].id
    assert after[3][0].reservation_id == before[3][0].reservation_id


def test_missing_candidate_is_a_noop(context):
    assert cleanup_pending_offer(999, context.factory, lambda: NOW) is False


def test_commit_failure_rolls_back_and_next_pass_recovers(context, pending):
    def fail(_session):
        raise RuntimeError("Injected cleanup commit failure")
    def failing_factory():
        db = context.factory()
        event.listen(db, "before_commit", fail)
        return db
    # The pass catches each record failure and keeps it eligible for the next poll.
    assert run_offer_cleanup_pass(failing_factory, clock=lambda: EXPIRY) == 0
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "COMPLETED" and offers[0].status == "PENDING"
    assert attempts[0].reconciliation_status == "NONE"
    assert holds[0].offer_id == pending
    assert cleanup(context) == 1


def test_expiry_and_leave_scans_deduplicate_candidates(context, pending):
    mark_leave(context, pending)
    # Two scans include the same ID, which must be processed only once.
    with patch("app.modules.reservations.offer_cleanup.cleanup_pending_offer", return_value=True) as close:
        assert cleanup(context) == 1
    close.assert_called_once()


def test_cleanup_and_claim_serialize_without_releasing_accepted_capacity(context, pending):
    barrier = Barrier(2)
    def accept():
        barrier.wait(timeout=10)
        try:
            return claim(context, pending)
        except HTTPException as error:
            assert error.status_code == 409
            return None
    def expire():
        barrier.wait(timeout=10)
        return cleanup(context)
    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted, expired = pool.submit(accept), pool.submit(expire)
        result, changed = accepted.result(timeout=15), expired.result(timeout=15)
    _, _, offers, holds = snapshot(context)
    if result is not None:
        assert changed == 0 and offers[0].status == "CLAIMED"
        assert holds[0].reservation_id == int(result["id"])
    else:
        assert changed == 1 and offers[0].status == "EXPIRED"
        assert holds[0].queue_operation_id == context.operation_id
    assert len(holds) == 1


def test_concurrent_cleanup_closes_once(context, pending):
    barrier = Barrier(2)
    def expire(_index):
        barrier.wait(timeout=10)
        return cleanup(context)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(expire, range(2))) == 1
    with context.factory() as db:
        history = list(db.scalars(select(ResourceAllocation).where(
            ResourceAllocation.offer_id == pending,
        )))
        assert len(history) == 1 and history[0].released_at == EXPIRY


def test_local_queue_cleanup_releases_reopened_hold_despite_required_delivery(context, pending):
    decline(context, pending)
    run_queue_cleanup_pass(context.factory, clock=lambda: END)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "CLOSED" and operation.close_reason == "INTERVAL_ENDED"
    assert attempts[0].status == "ACKNOWLEDGED"
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert offers[0].status == "DECLINED" and offers[0].closed_at == NOW
    assert holds == []
    run_queue_cleanup_pass(context.factory, clock=lambda: END + timedelta(seconds=30))
    assert snapshot(context)[0].finished_at == END
