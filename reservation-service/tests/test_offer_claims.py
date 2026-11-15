"""Claim transactions on PostgreSQL; coordination is explicitly test supplied."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import Mock

import pytest
from app.models import Offer, Reservation
from app.modules.reservations.claim_dependencies import get_claim_coordination_check
from app.modules.reservations.dependencies import BookingContext, get_booking_context
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.offer_claims import claim_offer
from app.modules.reservations.schemas import ReservationCreateBody
from app.modules.reservations.service import BookingResource, create_reservation
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import DisconnectionError
from test_queue_processing import (
    END,
    NOW,
    START,
    run,
    seed_counted,
    snapshot,
)
from test_queue_processing import (
    context as queue_context,
)
from test_queue_processing import (
    engine as queue_engine,
)

# Register the existing isolated PostgreSQL fixtures without copying their setup.
context = queue_context
engine = queue_engine


def allow_test_claim(_db, _offer):
    """Test only: does not prove the deferred claim/leave protocol."""


def resource(kind="ROOM", status="ACTIVE"):
    return lambda resource_id: BookingResource(id=resource_id, kind=kind, status=status)


def claim(context, offer_id, **kwargs):
    with context.factory() as db:
        return claim_offer(
            db, kwargs.pop("user_id", 7), offer_id,
            get_resource=kwargs.pop("get_resource", resource()),
            check_coordination=kwargs.pop("check_coordination", allow_test_claim),
            clock=kwargs.pop("clock", lambda: NOW), **kwargs,
        )


@pytest.fixture
def pending(context):
    run(context)
    return snapshot(context)[2][0].id


@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
def test_future_claim_transfers_same_hold_and_saves_delivery(context, pending, kind):
    old_hold = snapshot(context)[3][0].id
    result = claim(context, pending, get_resource=resource(kind))
    _, attempts, offers, holds = snapshot(context)
    assert offers[0].status == "CLAIMED" and offers[0].claimed_at == NOW
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert len(holds) == 1 and holds[0].id == old_hold
    assert holds[0].offer_id is None and holds[0].queue_operation_id is None
    assert holds[0].reservation_id == int(result["id"])
    assert (holds[0].start_time, holds[0].end_time) == (START, END)
    with context.factory() as db:
        saved = db.get(Reservation, int(result["id"]))
        assert saved.offer_id == pending and saved.user_id == 7
        assert saved.checkin_deadline == (START + timedelta(minutes=15) if kind == "ROOM" else None)


def test_replay_at_cap_skips_resource_and_coordination_even_after_expiry(context, pending):
    seed_counted(context, 1)
    first = claim(context, pending)
    unavailable = Mock(side_effect=AssertionError("Replay must not call dependencies"))
    second = claim(context, pending, get_resource=unavailable,
                   check_coordination=unavailable, clock=lambda: END)
    assert first == second
    with context.factory() as db:
        assert db.scalar(select(func.count()).select_from(Reservation).where(
            Reservation.offer_id == pending,
        )) == 1


@pytest.mark.parametrize("user_id,code", [(8, "OFFER_NOT_FOUND"), (7, "OFFER_NOT_FOUND")])
def test_missing_and_foreign_offers_are_hidden(context, pending, user_id, code):
    lookup = Mock(side_effect=AssertionError("Must reject before metadata lookup"))
    with pytest.raises(HTTPException) as error:
        claim(context, pending if user_id == 8 else pending + 100, user_id=user_id,
              get_resource=lookup)
    assert error.value.status_code == 404 and error.value.detail["code"] == code


@pytest.mark.parametrize("now,code", [
    (NOW + timedelta(minutes=5), "OFFER_EXPIRED"),
    (NOW + timedelta(minutes=6), "OFFER_EXPIRED"),
])
def test_expired_claim_preserves_pending_hold(context, pending, now, code):
    with pytest.raises(HTTPException) as error:
        claim(context, pending, clock=lambda: now)
    assert error.value.detail["code"] == code
    assert snapshot(context)[2][0].status == "PENDING"
    assert snapshot(context)[3][0].offer_id == pending


@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
@pytest.mark.parametrize("claim_time,allowed", [
    (START - timedelta(microseconds=1), True),
    (START, True),
    (START + timedelta(microseconds=1), True),
    (END - timedelta(minutes=15), True),
    (END - timedelta(minutes=15) + timedelta(microseconds=1), False),
])
def test_remaining_time_boundaries_preserve_queue_and_match_allocation(
    context, pending, kind, claim_time, allowed,
):
    # Readiness shortly before the claim keeps the normal five minute TTL valid.
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.ready_at = offer.acknowledged_at = claim_time - timedelta(minutes=1)
        offer.expires_at = min(offer.ready_at + timedelta(minutes=5), END)
        db.commit()
    original_hold = snapshot(context)[3][0]
    if not allowed:
        with pytest.raises(HTTPException) as error:
            claim(context, pending, get_resource=resource(kind), clock=lambda: claim_time)
        assert error.value.status_code == 409
        assert error.value.detail["code"] == "INSUFFICIENT_TIME"
        _, attempts, offers, holds = snapshot(context)
        assert offers[0].status == "PENDING" and offers[0].claimed_at is None
        assert attempts[0].reconciliation_status == "NONE"
        assert holds[0].id == original_hold.id and holds[0].offer_id == pending
        assert (holds[0].start_time, holds[0].end_time) == (START, END)
        with context.factory() as db:
            assert db.scalar(select(func.count()).select_from(Reservation).where(
                Reservation.offer_id == pending,
            )) == 0
        return

    result = claim(context, pending, get_resource=resource(kind), clock=lambda: claim_time)
    expected_start = max(claim_time, START)
    _, _, offers, holds = snapshot(context)
    assert (offers[0].queue_start, offers[0].queue_end) == (START, END)
    assert (offers[0].start_time, offers[0].end_time) == (START, END)
    assert offers[0].claimed_at == claim_time
    assert holds[0].id == original_hold.id and holds[0].offer_id is None
    assert holds[0].reservation_id == int(result["id"])
    assert (holds[0].start_time, holds[0].end_time) == (expected_start, END)
    assert datetime.fromisoformat(result["startTime"]) == expected_start
    with context.factory() as db:
        saved = db.get(Reservation, int(result["id"]))
        assert (saved.start_time, saved.end_time) == (expected_start, END)
        assert saved.checkin_deadline == (
            expected_start + timedelta(minutes=15) if kind == "ROOM" else None
        )
    # A lost response replay must not shorten the booking or renew its deadline.
    unavailable = Mock(side_effect=AssertionError("Replay must use the saved result"))
    assert claim(context, pending, get_resource=unavailable,
                 check_coordination=unavailable, clock=lambda: END) == result


@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
def test_remaining_time_transfer_rolls_back_original_interval(context, pending, kind):
    claim_time = END - timedelta(minutes=15)
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.ready_at = offer.acknowledged_at = claim_time - timedelta(minutes=1)
        offer.expires_at = claim_time + timedelta(minutes=4)
        db.commit()

    def fail(_session):
        raise RuntimeError("Injected failure after interval transfer")
    with context.factory() as db:
        event.listen(db, "before_commit", fail)
        with pytest.raises(RuntimeError, match="Injected"):
            claim_offer(db, 7, pending, get_resource=resource(kind),
                        check_coordination=allow_test_claim, clock=lambda: claim_time)
    _, attempts, offers, holds = snapshot(context)
    assert offers[0].status == "PENDING" and offers[0].claimed_at is None
    assert attempts[0].reconciliation_status == "NONE"
    assert holds[0].offer_id == pending and holds[0].reservation_id is None
    assert (holds[0].start_time, holds[0].end_time) == (START, END)
    with context.factory() as db:
        assert db.scalar(select(func.count()).select_from(Reservation).where(
            Reservation.offer_id == pending,
        )) == 0


@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
@pytest.mark.parametrize("claim_time", [START + timedelta(minutes=5), END])
def test_expiry_still_rejects_remaining_time_claims(context, pending, kind, claim_time):
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.ready_at = offer.acknowledged_at = START
        offer.expires_at = START + timedelta(minutes=5)
        db.commit()
    with pytest.raises(HTTPException) as error:
        claim(context, pending, get_resource=resource(kind), clock=lambda: claim_time)
    assert error.value.detail["code"] == "OFFER_EXPIRED"
    assert snapshot(context)[2][0].status == "PENDING"
    assert snapshot(context)[3][0].offer_id == pending


def test_cap_rejection_preserves_offer(context, pending):
    seed_counted(context, 2)
    with pytest.raises(HTTPException) as error:
        claim(context, pending)
    assert error.value.detail["code"] == "RESERVATION_LIMIT_REACHED"
    assert snapshot(context)[3][0].offer_id == pending


@pytest.mark.parametrize("lookup,code", [
    (lambda _id: None, "RESOURCE_UNAVAILABLE"),
    (resource(status="MAINTENANCE"), "RESOURCE_UNAVAILABLE"),
])
def test_ineligible_resource_preserves_offer(context, pending, lookup, code):
    with pytest.raises(HTTPException) as error:
        claim(context, pending, get_resource=lookup)
    assert error.value.detail["code"] == code
    assert snapshot(context)[3][0].offer_id == pending


def test_recorded_leave_boundary_rejects_without_mutation(context, pending):
    def reject(_db, _offer):
        raise reservation_error(409, "WAITLIST_ENTRY_NOT_ACTIVE", "You left this queue.")
    with pytest.raises(HTTPException) as error:
        claim(context, pending, check_coordination=reject)
    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert snapshot(context)[2][0].status == "PENDING"


def test_failure_after_writes_rolls_back_entire_claim(context, pending):
    def fail(_session):
        raise RuntimeError("Injected failure before commit")
    with context.factory() as db:
        event.listen(db, "before_commit", fail)
        with pytest.raises(RuntimeError, match="Injected"):
            claim_offer(db, 7, pending, get_resource=resource(),
                        check_coordination=allow_test_claim, clock=lambda: NOW)
    _, attempts, offers, holds = snapshot(context)
    assert offers[0].status == "PENDING" and offers[0].claimed_at is None
    assert holds[0].offer_id == pending and holds[0].reservation_id is None
    assert attempts[0].reconciliation_status == "NONE"
    assert claim(context, pending)["status"] == "CONFIRMED"


def test_concurrent_claims_at_last_account_place_return_one_result(context, pending):
    seed_counted(context, 1)
    barrier = Barrier(2)
    def lookup(resource_id):
        barrier.wait(timeout=10)
        return resource()(resource_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim(context, pending, get_resource=lookup), range(2)))
    assert results[0] == results[1]
    assert len(snapshot(context)[3]) == 2


def test_claim_and_real_direct_booking_share_last_account_place(context, pending):
    seed_counted(context, 1)
    barrier = Barrier(2)
    def lookup(resource_id):
        barrier.wait(timeout=10)
        return resource()(resource_id)
    def book():
        with context.factory() as db:
            start = datetime.now(UTC) + timedelta(days=1)
            return create_reservation(db, 7, ReservationCreateBody(
                resourceId=999, startTime=start, endTime=start + timedelta(hours=1),
            ), get_resource=lookup, settings=context.settings)
    def execute(action):
        try:
            return action()
        except HTTPException as error:
            return error.detail["code"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(execute, [lambda: claim(context, pending, get_resource=lookup), book]))
    assert sum(isinstance(result, dict) for result in results) == 1
    assert "RESERVATION_LIMIT_REACHED" in results


def test_storage_outage_is_retryable_and_rolls_back():
    db = Mock()
    db.scalar.side_effect = DisconnectionError()
    with pytest.raises(HTTPException) as error:
        claim_offer(db, 7, 1, get_resource=resource(), check_coordination=allow_test_claim)
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "CLAIM_STORAGE_UNAVAILABLE"
    assert error.value.detail["retryable"] is True
    db.rollback.assert_called_once()


def test_dependency_outage_preserves_offer(context, pending):
    def unavailable(_resource_id):
        raise reservation_error(503, "RESOURCE_SERVICE_UNAVAILABLE", "Please retry.")
    with pytest.raises(HTTPException) as error:
        claim(context, pending, get_resource=unavailable)
    assert error.value.status_code == 503
    assert snapshot(context)[3][0].offer_id == pending


def test_expiry_rechecked_after_coordination_wait(context, pending):
    from threading import Event
    waiting, release = Event(), Event()
    def check(_db, _offer):
        waiting.set()
        assert release.wait(timeout=10)
    def attempt():
        with pytest.raises(HTTPException) as error:
            claim(context, pending, check_coordination=check,
                  clock=lambda: NOW + timedelta(minutes=5))
        return error.value.detail["code"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(attempt)
        assert waiting.wait(timeout=10)
        release.set()
        assert future.result(timeout=10) == "OFFER_EXPIRED"
    assert snapshot(context)[2][0].status == "PENDING"


def test_public_route_blocks_new_claims_until_coordination_and_replays_success(context, pending):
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
            yield db
    previous = app.dependency_overrides.copy()
    try:
        app.dependency_overrides[get_db] = database
        app.dependency_overrides[get_booking_context] = lambda: BookingContext(7, resource())
        with TestClient(app) as client:
            url = f"/api/v1/reservations/offers/{pending}/claim"
            blocked = client.post(url)
            assert blocked.status_code == 503
            assert blocked.json()["detail"]["code"] == "CLAIM_COORDINATION_UNAVAILABLE"
            assert blocked.headers["Retry-After"] == "5"
            assert snapshot(context)[2][0].status == "PENDING"
            app.dependency_overrides[get_claim_coordination_check] = lambda: allow_test_claim
            # HTTP calls use real server time; keep this isolated future offer valid.
            accepted = client.post(url)
            assert accepted.status_code == 200, accepted.text
            app.dependency_overrides.pop(get_claim_coordination_check)
            replay = client.post(url)
            assert replay.status_code == 200 and replay.json() == accepted.json()
            assert replay.headers["Cache-Control"] == "no-store"
            assert client.post("/api/v1/reservations/offers/0/claim").status_code == 422
    finally:
        app.dependency_overrides = previous


def test_claim_route_requires_authentication():
    from app.core.db import get_db
    from app.main import app
    previous = app.dependency_overrides.copy()
    try:
        app.dependency_overrides[get_db] = lambda: Mock()
        with TestClient(app) as client:
            response = client.post("/api/v1/reservations/offers/1/claim")
        assert response.status_code == 401
        assert response.headers["Cache-Control"] == "no-store"
    finally:
        app.dependency_overrides = previous
