"""Notification listing ownership checks backed by real storage."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from test_notification_storage import notice

CREATED = datetime(2020, 1, 6, 14, tzinfo=UTC)


@pytest.fixture(name="db")
def db_fixture(notification_db):
    return notification_db


@pytest.fixture
def api(db):
    from app.accounts import CurrentAccount
    from app.auth import get_current_account
    from app.core.db import get_db
    from app.main import app

    account = {"id": "7", "role": "student"}
    previous = app.dependency_overrides.copy()
    app.dependency_overrides = {
        get_db: lambda: db,
        get_current_account: lambda: CurrentAccount(**account),
    }
    try:
        with TestClient(app) as client:
            yield client, account
    finally:
        app.dependency_overrides = previous


def save(db, **changes):
    item = notice(created_at=CREATED, **changes)
    db.add(item)
    db.commit()
    return item.id


def test_empty_list(api):
    client, _ = api
    response = client.get("/api/v1/notifications")
    assert response.status_code == 200
    assert response.json() == {"items": [], "limit": 20, "offset": 0, "hasMore": False}
    assert response.headers["cache-control"] == "no-store"


def test_list_uses_owner_and_stable_newest_order_with_pagination(api, db):
    client, _ = api
    first = save(db)
    second = save(db, event_id=121)
    # A later timestamp sorts first; equal timestamps use descending ID.
    item = notice(event_id=122, created_at=CREATED + timedelta(minutes=1))
    db.add(item)
    db.commit()
    newest = item.id
    save(db, user_id=8)

    response = client.get("/api/v1/notifications?limit=2")
    assert response.status_code == 200
    page = response.json()
    assert [item["id"] for item in page["items"]] == [str(newest), str(second)]
    assert page["hasMore"] is True
    assert page["items"][0]["eventType"] == "BOOKING_CONFIRMED"
    assert page["items"][0]["eventId"] == "122"
    assert page["items"][0]["readAt"] is None
    assert "userId" not in page["items"][0]

    last = client.get("/api/v1/notifications?limit=2&offset=2").json()
    assert [item["id"] for item in last["items"]] == [str(first)]
    assert last["hasMore"] is False
    assert last["offset"] == 2


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_client_cannot_choose_list_owner(api, db, role):
    client, account = api
    account["role"] = role
    owned = save(db)
    save(db, user_id=8)
    response = client.get("/api/v1/notifications?userId=8")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(owned)]


@pytest.mark.parametrize("query", [
    "limit=0", "limit=101", "limit=abc", "offset=-1", "offset=9223372036854775808",
])
def test_invalid_pagination_is_rejected(api, query):
    client, _ = api
    response = client.get("/api/v1/notifications?" + query)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("method,path", [
    ("get", "/api/v1/notifications"),
])
def test_anonymous_access_is_rejected(api, method, path):
    from app.auth import get_current_account
    from app.main import app

    client, _ = api
    app.dependency_overrides.pop(get_current_account)
    response = getattr(client, method)(path)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"


@pytest.mark.parametrize("method,path", [
    ("get", "/api/v1/notifications"),
])
@pytest.mark.parametrize("backend_status,expected", [(401, 401), (503, 503)])
def test_inactive_or_unverifiable_accounts_cannot_access(api, method, path, backend_status, expected):
    from app.auth import get_backend_client, get_current_account
    from app.main import app

    client, _ = api
    app.dependency_overrides.pop(get_current_account)
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(backend_status)
    )) as backend:
        app.dependency_overrides[get_backend_client] = lambda: backend
        response = getattr(client, method)(path, headers={"Authorization": "Bearer test-token"})
    assert response.status_code == expected
