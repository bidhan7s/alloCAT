"""Owned offer lookup and expiry information on real isolated PostgreSQL storage."""

from datetime import datetime
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth import get_backend_client
from app.core.db import get_db
from app.main import app
from app.models import Offer, ResourceAllocation
from app.modules.reservations.offer_details import get_offer_details
from test_queue_processing import NOW, run
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine


@pytest.fixture
def pending(context):
    run(context)
    with context.factory() as db:
        return db.scalar(select(Offer.id))


@pytest.fixture
def api(context, monkeypatch):
    account = {"id": "7", "role": "student"}

    def handler(request):
        assert request.url.path == "/api/v1/users/me"
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(200, json=account)

    def backend_client():
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            yield client

    def database():
        with context.factory() as db:
            yield db

    monkeypatch.setattr(app, "dependency_overrides", {
        get_db: database, get_backend_client: backend_client,
    })
    with TestClient(app) as client:
        yield client, account


def lookup(client, offer_id, suffix=""):
    return client.get(f"/api/v1/reservations/offers/{offer_id}{suffix}",
                      headers={"Authorization": "Bearer test-token"})


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_owned_details_use_verified_account_and_string_ids(api, pending, role):
    client, account = api
    account["role"] = role
    response = lookup(client, pending, "?userId=999")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert result["id"] == str(pending)
    assert result["resourceId"] == "12"
    assert result["status"] == "PENDING"
    assert result["leaveRequestedAt"] is None
    assert datetime.fromisoformat(result["expiresAt"]) > datetime.fromisoformat(result["readyAt"])
    assert datetime.fromisoformat(result["serverTime"]).tzinfo is not None
    assert set(result) == {
        "id", "resourceId", "status", "startTime", "endTime", "readyAt", "expiresAt",
        "leaveRequestedAt", "serverTime",
    }


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_foreign_and_missing_offers_are_indistinguishable(api, pending, role):
    client, account = api
    account.update(id="8", role=role)
    foreign = lookup(client, pending, "?userId=7")
    missing = lookup(client, 9223372036854775807)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["detail"]["code"] == "OFFER_NOT_FOUND"
    assert foreign.headers["cache-control"] == "no-store"


def test_unready_offer_is_hidden_even_from_owner(api, context):
    context.hooks["/api/v1/internal/waitlists/acknowledge"] = lambda request, body: httpx.Response(503, json={})
    with pytest.raises(HTTPException) as error:
        run(context)
    assert error.value.status_code == 503
    with context.factory() as db:
        offer = db.scalar(select(Offer))
        assert offer.ready_at is None
        offer_id = offer.id
    client, _ = api
    response = lookup(client, offer_id)
    assert response.status_code == 404


def test_expiry_can_be_detected_before_worker_updates_status_and_lookup_is_read_only(context, pending):
    with context.factory() as db:
        offer = db.get(Offer, pending)
        hold = db.scalar(select(ResourceAllocation).where(ResourceAllocation.offer_id == pending))
        before = (offer.status, offer.expires_at, offer.closed_at, hold.id, hold.released_at)
        result = get_offer_details(db, 7, pending, clock=lambda: offer.expires_at)
        assert result.status == "PENDING"
        assert result.server_time >= result.expires_at
        assert not db.new and not db.dirty and not db.deleted
        db.rollback()
    with context.factory() as db:
        offer = db.get(Offer, pending)
        hold = db.scalar(select(ResourceAllocation).where(ResourceAllocation.offer_id == pending))
        assert (offer.status, offer.expires_at, offer.closed_at, hold.id, hold.released_at) == before


def test_recorded_leave_is_visible_without_changing_offer(api, context, pending):
    with context.factory() as db:
        db.get(Offer, pending).leave_requested_at = NOW
        db.commit()
    client, _ = api
    response = lookup(client, pending)
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["leaveRequestedAt"]) == NOW
    assert response.json()["status"] == "PENDING"


@pytest.mark.parametrize("status,reason", [
    ("EXPIRED", "TTL_ELAPSED"),
    ("DECLINED", "RECIPIENT_DECLINED"),
    ("INVALIDATED", "WAITLIST_ENTRY_NOT_ACTIVE"),
])
def test_closed_offer_history_keeps_current_status(api, context, pending, status, reason):
    with context.factory() as db:
        offer = db.get(Offer, pending)
        offer.status, offer.close_reason, offer.closed_at = status, reason, offer.expires_at
        hold = db.scalar(select(ResourceAllocation).where(ResourceAllocation.offer_id == pending))
        hold.released_at = offer.expires_at
        db.commit()
    client, _ = api
    response = lookup(client, pending)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == status


def test_claimed_offer_remains_available_to_its_owner(api, context, pending):
    from test_offer_claims import claim

    claim(context, pending)
    client, _ = api
    response = lookup(client, pending)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CLAIMED"


@pytest.mark.parametrize("offer_id", ["0", "-1", "bad", "9223372036854775808"])
def test_invalid_offer_ids_are_rejected(api, offer_id):
    client, _ = api
    response = lookup(client, offer_id)
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"


def test_missing_token_is_rejected(api):
    client, _ = api
    response = client.get("/api/v1/reservations/offers/1")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_database_failure_is_retryable_and_does_not_disclose_details():
    db = Mock(spec=Session)
    db.scalar.side_effect = OperationalError("private query", {}, Exception("private database"))
    with pytest.raises(HTTPException) as error:
        get_offer_details(db, 7, 42)
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "OFFER_CHECK_UNAVAILABLE"
    assert error.value.detail["retryable"] is True
    assert "private" not in str(error.value.detail)
    db.commit.assert_not_called()
