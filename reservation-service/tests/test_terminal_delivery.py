"""Real local storage, simulated responses for the provisional closure peer."""

import json

import httpx
import pytest
from sqlalchemy import event, select, text
from fastapi import HTTPException

from app.models import Offer, QueueSelectionAttempt
from app.modules.reservations.offer_cleanup import run_offer_cleanup_pass
from app.modules.reservations.queue_processing import run_queue_cleanup_pass
from app.modules.reservations.terminal_delivery import run_terminal_delivery_pass
from test_offer_claims import claim
from test_offer_declines import decline
from test_queue_processing import END, NOW, run, snapshot
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine


@pytest.fixture
def pending(context):
    run(context)
    return snapshot(context)[2][0].id


def close(context, offer_id, outcome):
    if outcome == "DECLINED":
        decline(context, offer_id)
    else:
        with context.factory() as db:
            offer = db.get(Offer, offer_id)
            if outcome == "LEFT":
                offer.leave_requested_at = NOW
            db.commit()
            expiry = offer.expires_at
        run_offer_cleanup_pass(context.factory, clock=lambda: expiry)
        if outcome == "INVALIDATED":
            with context.factory() as db:
                offer = db.get(Offer, offer_id)
                offer.status, offer.close_reason = "INVALIDATED", "RESOURCE_INELIGIBLE"
                db.commit()


def deliver(context, handler, *, factory=None):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        run_terminal_delivery_pass(factory or context.factory, client, context.settings)


@pytest.mark.parametrize("outcome,status", [
    ("DECLINED", "CANCELLED"), ("LEFT", "CANCELLED"),
    ("EXPIRED", "OFFER_EXPIRED"), ("INVALIDATED", "OFFER_EXPIRED"),
    ("EXPIRED", "CANCELLED"), ("INVALIDATED", "CANCELLED"),
])
def test_verified_delivery_records_done_without_advancing(context, pending, outcome, status):
    close(context, pending, outcome)
    before = snapshot(context)
    calls = []
    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        assert request.url.path == "/api/v1/internal/waitlists/close-offer"
        assert request.headers["Authorization"] == "Service " + context.settings.waitlist_internal_token.get_secret_value()
        assert body == {"operationId": str(before[1][0].operation_id), "entryId": "42",
                        "offerId": str(pending), "outcome": outcome}
        return httpx.Response(200, json={**body, "status": status})
    deliver(context, handler)
    deliver(context, handler)
    operation, attempts, offers, holds = snapshot(context)
    assert len(calls) == 1 and len(attempts) == 1
    assert attempts[0].status == "ACKNOWLEDGED" and attempts[0].reconciliation_status == "DONE"
    assert attempts[0].finished_at == before[1][0].finished_at
    assert offers[0].status == before[2][0].status and offers[0].closed_at == before[2][0].closed_at
    assert operation.status == before[0].status and holds[0].id == before[3][0].id


@pytest.mark.parametrize("failure", [
    "timeout", "missing", "auth", "conflict", "binding_conflict", "unavailable",
    "invalid_json", "null", "wrong_id", "wrong_operation", "wrong_outcome", "claimed",
    "missing_field", "extra_field", "wrong_terminal",
])
def test_unverified_delivery_remains_required(context, pending, failure):
    decline(context, pending)
    def handler(request):
        body = json.loads(request.content)
        if failure == "timeout":
            raise httpx.ReadTimeout("Lost response", request=request)
        if failure in ("missing", "auth", "unavailable"):
            return httpx.Response({"missing": 404, "auth": 401, "unavailable": 503}[failure], json={"detail": "Unavailable"})
        if failure in ("conflict", "binding_conflict"):
            code = "WAITLIST_ENTRY_NOT_ACTIVE" if failure == "conflict" else "OPERATION_CONFLICT"
            return httpx.Response(409, json={"detail": {"code": code}})
        if failure == "invalid_json":
            return httpx.Response(200, text="not JSON")
        if failure == "null":
            return httpx.Response(200, text="null")
        response = {**body, "status": "CANCELLED"}
        if failure == "wrong_id":
            response["offerId"] = "999"
        elif failure == "wrong_operation":
            response["operationId"] = "wrong"
        elif failure == "wrong_outcome":
            response["outcome"] = "EXPIRED"
        elif failure == "claimed":
            response["status"] = "CLAIMED"
        elif failure == "wrong_terminal":
            response["status"] = "OFFER_EXPIRED"
        elif failure == "missing_field":
            del response["entryId"]
        else:
            response["extra"] = "unexpected"
        return httpx.Response(200, json=response)
    deliver(context, handler)
    operation, attempts, offers, holds = snapshot(context)
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert offers[0].status == "DECLINED" and offers[0].closed_at == NOW
    assert operation.status == "PROCESSING" and holds[0].queue_operation_id == operation.id


def test_lost_response_reuses_body_without_locks_and_cleanup_is_independent(context, pending):
    decline(context, pending)
    requests = []
    def handler(request):
        body = json.loads(request.content)
        requests.append(body)
        with context.factory() as db:
            db.execute(text("SELECT id FROM queue_processing_operations FOR UPDATE NOWAIT"))
            db.execute(select(QueueSelectionAttempt).with_for_update(nowait=True))
            db.execute(select(Offer).with_for_update(nowait=True))
        # Local time cleanup can commit while remote delivery is in progress.
        run_queue_cleanup_pass(context.factory, clock=lambda: END)
        if len(requests) == 1:
            raise httpx.ReadTimeout("Remote committed but response was lost", request=request)
        return httpx.Response(200, json={**body, "status": "CANCELLED"})
    deliver(context, handler)
    assert snapshot(context)[1][0].reconciliation_status == "REQUIRED"
    deliver(context, handler)
    operation, attempts, _, holds = snapshot(context)
    assert requests[0] == requests[1]
    assert operation.status == "CLOSED" and operation.finished_at == END
    assert attempts[0].reconciliation_status == "DONE" and len(attempts) == 1 and holds == []


def test_commit_failure_keeps_delivery_retryable(context, pending):
    decline(context, pending)
    def fail(_db):
        from sqlalchemy.exc import DisconnectionError
        raise DisconnectionError()
    def factory():
        db = context.factory()
        event.listen(db, "before_commit", fail)
        return db
    def handler(request):
        return httpx.Response(200, json={**json.loads(request.content), "status": "CANCELLED"})
    deliver(context, handler, factory=factory)
    assert snapshot(context)[1][0].reconciliation_status == "REQUIRED"
    deliver(context, handler)
    assert snapshot(context)[1][0].reconciliation_status == "DONE"


def test_changed_local_outcome_cannot_be_marked_delivered(context, pending):
    decline(context, pending)
    def handler(request):
        with context.factory() as db:
            offer = db.get(Offer, pending)
            offer.status, offer.close_reason = "EXPIRED", "TTL_ELAPSED"
            db.commit()
        return httpx.Response(200, json={**json.loads(request.content), "status": "CANCELLED"})
    deliver(context, handler)
    assert snapshot(context)[1][0].reconciliation_status == "REQUIRED"


def test_claimed_offers_are_left_to_existing_claim_delivery(context, pending):
    claim(context, pending)
    deliver(context, lambda _request: pytest.fail("Terminal pass must not deliver a claim"))
    assert snapshot(context)[1][0].reconciliation_status == "REQUIRED"


def test_pre_readiness_invalidation_keeps_its_acknowledgment_obligation(context):
    context.hooks["/api/v1/internal/waitlists/acknowledge"] = lambda _req, _body: httpx.Response(503, json={})
    with pytest.raises(HTTPException):
        run(context)
    run_queue_cleanup_pass(context.factory, clock=lambda: END)
    assert snapshot(context)[2][0].ready_at is None
    deliver(context, lambda _request: pytest.fail("Unready invalidation needs separate reconciliation"))
    assert snapshot(context)[1][0].reconciliation_status == "REQUIRED"
