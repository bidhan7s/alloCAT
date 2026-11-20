"""Public offer reads over a migrated PostgreSQL database."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.accounts import CurrentAccount
from app.auth import get_current_account
from app.core.db import get_db
from app.main import app
from app.models import Offer
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_queue_processing import run, snapshot
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine
URL = "/api/v1/reservations/offers"


@pytest.fixture
def client(context, monkeypatch):
    def database():
        with context.factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    with TestClient(app) as client:
        yield client


def sign_in(monkeypatch, account):
    monkeypatch.setitem(app.dependency_overrides, get_current_account, lambda: account)


def test_lists_actual_interval_and_stored_expiry(client, context, monkeypatch):
    run(context)
    _, _, [offer], [hold] = snapshot(context)
    sign_in(monkeypatch, CurrentAccount(id="7", role="student"))

    response = client.get(URL)

    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {"items": [{
        "offerId": str(offer.id),
        "waitlistEntryId": "42",
        "startTime": offer.start_time.isoformat().replace("+00:00", "Z"),
        "endTime": offer.end_time.isoformat().replace("+00:00", "Z"),
        "expiresAt": offer.expires_at.isoformat().replace("+00:00", "Z"),
    }]}
    _, _, [current], [current_hold] = snapshot(context)
    assert current.status == "PENDING" and current.expires_at == offer.expires_at
    assert current_hold.id == hold.id and current_hold.offer_id == offer.id


def test_other_account_receives_no_offers(client, context, monkeypatch):
    run(context)
    sign_in(monkeypatch, CurrentAccount(id="8", role="student"))

    # A supplied account ID cannot override the authenticated account.
    response = client.get(URL, params={"userId": "7"})

    assert response.status_code == 200
    assert response.json() == {"items": []}


@pytest.mark.parametrize("state", ["awaiting_ack", "expired", "leave_requested"])
def test_unavailable_offers_are_excluded(client, context, monkeypatch, state):
    if state == "awaiting_ack":
        context.hooks["/api/v1/internal/waitlists/acknowledge"] = (
            lambda _request, _body: httpx.Response(503)
        )
        with pytest.raises(HTTPException) as error:
            run(context)
        assert error.value.status_code == 503
    else:
        run(context)
    _, _, [saved], _ = snapshot(context)
    with context.factory() as db:
        offer = db.get(Offer, saved.id)
        if state == "expired":
            expired_at = datetime.now(UTC) - timedelta(minutes=1)
            offer.expires_at = expired_at
            offer.created_at = offer.acknowledged_at = offer.ready_at = expired_at - timedelta(minutes=5)
        elif state == "leave_requested":
            offer.leave_requested_at = offer.ready_at
        else:
            assert offer.status == "AWAITING_ACK"
        db.commit()
    sign_in(monkeypatch, CurrentAccount(id="7", role="student"))

    response = client.get(URL)

    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_offer_list_requires_a_student(monkeypatch):
    with TestClient(app) as client:
        signed_out = client.get(URL)
        assert signed_out.status_code == 401
        assert signed_out.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"

        sign_in(monkeypatch, CurrentAccount(id="7", role="administrator"))
        administrator = client.get(URL)
        assert administrator.status_code == 403
        assert administrator.json()["detail"]["code"] == "STUDENT_ROLE_REQUIRED"
