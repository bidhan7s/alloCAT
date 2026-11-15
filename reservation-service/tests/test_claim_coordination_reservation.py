"""Reservation coordination with real storage and simulated Waitlist responses."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from app.models import QueueSelectionAttempt
from app.modules.reservations.claim_delivery import run_claim_delivery_pass
from app.modules.reservations.claim_dependencies import _check_recorded_leave
from app.modules.reservations.offer_leave import record_offer_leave
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from test_offer_claims import claim, resource
from test_offer_claims import context as queue_context
from test_offer_claims import engine as queue_engine
from test_offer_claims import pending as pending_offer
from test_queue_processing import NOW, snapshot

context = queue_context
engine = queue_engine
pending = pending_offer


def leave(context, pending, **kwargs):
    offer = snapshot(context)[2][0]
    with context.factory() as db:
        return record_offer_leave(
            db, pending, kwargs.pop("operation_id", offer.selection_operation_id),
            kwargs.pop("entry_id", offer.waitlist_entry_id), kwargs.pop("user_id", offer.user_id),
            clock=lambda: NOW,
        )


def test_leave_marker_is_replayed_and_blocks_claim_without_releasing(context, pending):
    first = leave(context, pending)
    assert first["outcome"] == "LEAVE_RECORDED"
    assert leave(context, pending) == first
    with pytest.raises(HTTPException) as error:
        claim(context, pending, check_coordination=_check_recorded_leave)
    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    _, _, offers, holds = snapshot(context)
    assert offers[0].status == "PENDING" and offers[0].leave_requested_at == NOW
    assert holds[0].offer_id == pending and holds[0].released_at is None


def test_claim_winner_rejects_late_leave_marker(context, pending):
    result = claim(context, pending, check_coordination=_check_recorded_leave)
    assert leave(context, pending)["outcome"] == "CLAIMED"
    _, _, offers, holds = snapshot(context)
    assert offers[0].leave_requested_at is None
    assert holds[0].reservation_id == int(result["id"])


@pytest.mark.parametrize("mismatch", ["operation_id", "entry_id", "user_id"])
def test_leave_rejects_wrong_binding(context, pending, mismatch):
    with pytest.raises(HTTPException) as error:
        leave(context, pending, **{mismatch: uuid4() if mismatch == "operation_id" else 999})
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert snapshot(context)[2][0].leave_requested_at is None


def test_simultaneous_claim_and_leave_have_one_local_winner(context, pending):
    barrier = Barrier(2)
    def accept():
        def lookup(rid):
            barrier.wait(timeout=10)
            return resource()(rid)
        try:
            return claim(context, pending, get_resource=lookup, check_coordination=_check_recorded_leave)
        except HTTPException as error:
            return error.detail["code"]
    def cancel():
        barrier.wait(timeout=10)
        return leave(context, pending)
    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted, left = pool.submit(accept), pool.submit(cancel)
        accepted, left = accepted.result(timeout=15), left.result(timeout=15)
    if left["outcome"] == "LEAVE_RECORDED":
        assert accepted == "WAITLIST_ENTRY_NOT_ACTIVE"
    else:
        assert left["outcome"] == "CLAIMED" and isinstance(accepted, dict)


def test_migration_preserves_markers_and_forbids_claimed_with_marker(context, pending):
    leave(context, pending)
    with context.factory() as db:
        with pytest.raises(IntegrityError):
            db.execute(text("UPDATE offers SET leave_requested_at = NULL WHERE id=:id"), {"id": pending})
        db.rollback()
        with pytest.raises(IntegrityError):
            db.execute(text("UPDATE offers SET status='CLAIMED', claimed_at=:now WHERE id=:id"),
                       {"id": pending, "now": NOW})
        db.rollback()


@pytest.mark.parametrize("failure", ["timeout", "malformed", "conflict", "missing_endpoint"])
def test_failed_delivery_retains_obligation_and_booking(context, pending, failure):
    accepted = claim(context, pending)
    def handler(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("Lost response", request=request)
        if failure == "conflict":
            return httpx.Response(409, json={"detail": {"code": "WAITLIST_ENTRY_NOT_ACTIVE"}})
        if failure == "missing_endpoint":
            return httpx.Response(404, json={"detail": "Not Found"})
        return httpx.Response(200, json={"status": "CLAIMED"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        run_claim_delivery_pass(context.factory, client, context.settings)
    _, attempts, offers, holds = snapshot(context)
    assert attempts[0].reconciliation_status == "REQUIRED"
    assert offers[0].status == "CLAIMED" and holds[0].reservation_id == int(accepted["id"])


def test_delivery_after_lost_response_retries_same_binding_without_row_locks(context, pending):
    claim(context, pending)
    requests = []
    def handler(request):
        import json
        body = json.loads(request.content)
        requests.append(body)
        assert request.headers["Authorization"] == "Service " + context.settings.waitlist_internal_token.get_secret_value()
        # Another connection can acquire these locks during the HTTP request.
        with context.factory() as db:
            db.execute(text("SELECT id FROM offers WHERE id=:id FOR UPDATE NOWAIT"), {"id": pending})
            db.execute(select(QueueSelectionAttempt).with_for_update(nowait=True))
        if len(requests) == 1:
            raise httpx.ReadTimeout("Response lost after remote acceptance", request=request)
        return httpx.Response(200, json={**body, "status": "CLAIMED"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        run_claim_delivery_pass(context.factory, client, context.settings)
        assert snapshot(context)[1][0].reconciliation_status == "REQUIRED"
        # A fresh pass/session needs no client retry or unfinished queue operation.
        run_claim_delivery_pass(context.factory, client, context.settings)
        run_claim_delivery_pass(context.factory, client, context.settings)
    assert len(requests) == 2 and requests[0] == requests[1]
    assert snapshot(context)[1][0].reconciliation_status == "DONE"


def test_leave_endpoint_checks_service_auth_and_request_binding(context, pending):
    from app.core.config import get_settings
    from app.core.db import get_db
    from app.main import app
    token = "reservation-test-" + "c" * 32
    settings = context.settings.model_copy(update={"reservation_internal_token": SecretStr(token)})
    offer = snapshot(context)[2][0]
    body = {"operationId": str(offer.selection_operation_id), "entryId": str(offer.waitlist_entry_id),
            "userId": str(offer.user_id)}
    def database():
        with context.factory() as db:
            yield db
    previous = app.dependency_overrides.copy()
    try:
        app.dependency_overrides[get_db] = database
        app.dependency_overrides[get_settings] = lambda: settings
        with TestClient(app) as client:
            path = f"/api/v1/internal/offers/{pending}/leave"
            for headers in ({}, {"Authorization": "Bearer token"},
                            {"Authorization": "Service " + context.settings.waitlist_internal_token.get_secret_value()}):
                assert client.post(path, json=body, headers=headers).status_code == 401
            headers = {"Authorization": "Service " + token}
            assert client.post(path, json={**body, "entryId": "999"}, headers=headers).status_code == 409
            assert client.post(path, json={**body, "extra": True}, headers=headers).status_code == 422
            with patch("app.modules.reservations.offer_leave.datetime") as clock:
                clock.now.return_value = NOW
                response = client.post(path, json=body, headers=headers)
            assert response.status_code == 200 and response.json()["outcome"] == "LEAVE_RECORDED"
            assert response.headers["Cache-Control"] == "no-store"
    finally:
        app.dependency_overrides = previous


def test_reservation_credential_is_distinct_and_claims_default_off(context):
    assert context.settings.reservation_claims_enabled is False
    with pytest.raises(ValidationError):
        type(context.settings)(_env_file=None, database_url=str(context.settings.database_url),
                               backend_internal_token="same-token-" + "a" * 32,
                               reservation_internal_token="same-token-" + "a" * 32)
