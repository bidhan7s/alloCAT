"""Local declines preserve history, allocation safety and blocked queue work."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.exc import DisconnectionError

from app.models import Offer, ResourceAllocation
from app.modules.reservations.offer_declines import decline_offer
from test_offer_claims import claim
from test_queue_processing import END, NOW, run, snapshot
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine


@pytest.fixture
def pending(context):
    run(context)
    return snapshot(context)[2][0].id


def decline(context, offer_id, *, user_id=7, now=NOW):
    with context.factory() as db:
        return decline_offer(db, user_id, offer_id, clock=lambda: now)


def test_decline_retains_history_and_blocks_existing_processing(context, pending):
    before = snapshot(context)
    calls = len(context.calls)
    first = decline(context, pending)
    assert decline(context, pending, now=END) == first
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "PROCESSING" and operation.finished_at is None
    assert offers[0].status == "DECLINED" and offers[0].close_reason == "RECIPIENT_DECLINED"
    assert offers[0].closed_at == NOW and offers[0].ready_at == before[2][0].ready_at
    assert attempts[0].status == "ACKNOWLEDGED"
    assert attempts[0].finished_at == before[1][0].finished_at
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert len(holds) == 1 and holds[0].queue_operation_id == operation.id
    with context.factory() as db:
        old = db.get(ResourceAllocation, before[3][0].id)
        assert old.offer_id == pending and old.released_at == NOW
    run(context)
    assert len(context.calls) == calls
    assert len(snapshot(context)[1]) == len(snapshot(context)[2]) == 1


@pytest.mark.parametrize("user_id,offset", [(8, 0), (7, 100)])
def test_foreign_and_missing_offer_are_hidden(context, pending, user_id, offset):
    with pytest.raises(HTTPException) as error:
        decline(context, pending + offset, user_id=user_id)
    assert error.value.status_code == 404
    assert error.value.detail["code"] == "OFFER_NOT_FOUND"
    assert snapshot(context)[2][0].status == "PENDING"


def test_expired_pending_offer_is_not_declined(context, pending):
    with pytest.raises(HTTPException) as error:
        decline(context, pending, now=NOW + timedelta(minutes=5))
    assert error.value.detail["code"] == "OFFER_EXPIRED"
    assert snapshot(context)[3][0].offer_id == pending


def test_recorded_leave_is_not_overwritten(context, pending):
    with context.factory() as db:
        db.get(Offer, pending).leave_requested_at = NOW
        db.commit()
    with pytest.raises(HTTPException) as error:
        decline(context, pending)
    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert snapshot(context)[2][0].status == "PENDING"


def test_accepted_reservation_is_untouched(context, pending):
    claim(context, pending)
    before = snapshot(context)[3][0]
    with pytest.raises(HTTPException) as error:
        decline(context, pending)
    assert error.value.detail["code"] == "OFFER_NOT_DECLINABLE"
    after = snapshot(context)[3][0]
    assert after.id == before.id and after.reservation_id == before.reservation_id


def test_failure_rolls_back_closure_and_replacement(context, pending):
    def fail(_db):
        raise RuntimeError("Injected commit failure")
    with context.factory() as db:
        event.listen(db, "before_commit", fail)
        with pytest.raises(RuntimeError, match="Injected"):
            decline_offer(db, 7, pending, clock=lambda: NOW)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "COMPLETED" and offers[0].status == "PENDING"
    assert attempts[0].reconciliation_status == "NONE"
    assert len(holds) == 1 and holds[0].offer_id == pending


@pytest.mark.parametrize("remaining,expected", [(15, "PROCESSING"), (14, "CLOSED")])
def test_decline_remaining_time_protection(context, pending, remaining, expected):
    now = END - timedelta(minutes=remaining)
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.acknowledged_at = offer.ready_at = now - timedelta(minutes=1)
        offer.expires_at = now + timedelta(minutes=4)
        db.commit()
    decline(context, pending, now=now)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == expected
    assert len(holds) == (1 if remaining == 15 else 0)
    assert offers[0].status == "DECLINED" and attempts[0].reconciliation_status == "REQUIRED"


def test_claim_and_decline_have_one_winner(context, pending):
    barrier = Barrier(2)
    def execute(action):
        barrier.wait(timeout=10)
        try:
            return action()
        except HTTPException as error:
            return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(execute, [lambda: claim(context, pending), lambda: decline(context, pending)]))
    assert sum(isinstance(result, dict) for result in results) == 1
    assert 409 in results
    assert len(snapshot(context)[3]) == 1


def test_storage_failure_is_retryable():
    db = Mock()
    db.scalar.side_effect = DisconnectionError()
    with pytest.raises(HTTPException) as error:
        decline_offer(db, 7, 1)
    assert error.value.status_code == 503 and error.value.detail["retryable"] is True
    db.rollback.assert_called_once()


def test_concurrent_declines_return_same_saved_result(context, pending):
    barrier = Barrier(2)
    def execute(_index):
        barrier.wait(timeout=10)
        return decline(context, pending)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(execute, range(2)))
    assert results[0] == results[1]
    assert len(snapshot(context)[3]) == 1


@pytest.mark.parametrize("state,reason", [
    ("EXPIRED", "TTL_ELAPSED"), ("INVALIDATED", "INSUFFICIENT_TIME"),
])
def test_other_terminal_outcomes_are_preserved(context, pending, state, reason):
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.status, offer.closed_at, offer.close_reason = state, NOW, reason
        hold = db.scalar(select(ResourceAllocation).where(
            ResourceAllocation.offer_id == pending,
        ))
        hold.released_at = NOW
        db.commit()
    with pytest.raises(HTTPException) as error:
        decline(context, pending)
    assert error.value.detail["code"] == "OFFER_NOT_DECLINABLE"
    assert snapshot(context)[2][0].status == state


def test_public_decline_requires_authentication():
    from app.core.db import get_db
    from app.main import app
    previous = app.dependency_overrides.copy()
    try:
        app.dependency_overrides[get_db] = lambda: Mock()
        with TestClient(app) as client:
            response = client.post("/api/v1/reservations/offers/1/decline")
        assert response.status_code == 401
        assert response.headers["Cache-Control"] == "no-store"
    finally:
        app.dependency_overrides = previous


@pytest.mark.parametrize("session_timezone", ["UTC", "America/Chicago"])
def test_public_decline_auth_and_response(context, pending, session_timezone):
    from app.auth import get_current_account
    from app.accounts import CurrentAccount
    from app.core.db import get_db
    from app.main import app

    now = datetime.now(UTC)
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.created_at = now - timedelta(seconds=1)
        offer.acknowledged_at = offer.ready_at = now
        offer.expires_at = now + timedelta(minutes=5)
        db.commit()
    def database():
        with context.factory() as db:
            db.execute(
                text("SELECT set_config('TimeZone', :timezone, true)"),
                {"timezone": session_timezone},
            )
            yield db
    previous = app.dependency_overrides.copy()
    try:
        app.dependency_overrides[get_db] = database
        with TestClient(app) as client:
            url = f"/api/v1/reservations/offers/{pending}/decline"
            assert client.post(url).status_code == 401
            app.dependency_overrides[get_current_account] = lambda: CurrentAccount(id="7", role="student", status="ACTIVE")
            first = client.post(url)
            assert first.status_code == 200, first.text
            body = first.json()
            assert body["status"] == "DECLINED"
            assert datetime.fromisoformat(body["closedAt"]).utcoffset() == timedelta(0)
            replay = client.post(url)
            assert replay.status_code == 200, replay.text
            assert replay.json() == body
            assert first.headers["Cache-Control"] == "no-store"
            assert client.post("/api/v1/reservations/offers/0/decline").status_code == 422
    finally:
        app.dependency_overrides = previous
