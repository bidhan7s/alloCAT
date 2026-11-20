"""HTTP ownership checks backed by real notification storage."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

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
    assert response.json() == {
        "items": [], "limit": 20, "offset": 0, "hasMore": False, "hasUnread": False,
    }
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
def test_unread_status_covers_all_pages_and_refreshes_after_mark_read(api, db, role):
    client, account = api
    account["role"] = role
    unread_id = save(db)
    read_id = save(db, event_id=121, read_at=CREATED + timedelta(minutes=1))
    first = client.get("/api/v1/notifications?limit=1").json()
    assert [item["id"] for item in first["items"]] == [str(read_id)]
    assert first["items"][0]["readAt"] is not None
    assert first["hasUnread"] is True
    beyond = client.get("/api/v1/notifications?limit=1&offset=99").json()
    assert beyond["items"] == [] and beyond["hasUnread"] is True
    assert client.patch(f"/api/v1/notifications/{unread_id}/read").status_code == 200
    assert client.get("/api/v1/notifications?limit=1").json()["hasUnread"] is False


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_other_accounts_unread_notifications_do_not_affect_status(api, db, role):
    client, account = api
    account["role"] = role
    save(db, read_at=CREATED + timedelta(minutes=1))
    save(db, user_id=8)
    result = client.get("/api/v1/notifications?userId=8").json()
    assert result["hasUnread"] is False
    assert len(result["items"]) == 1


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_client_cannot_choose_list_owner(api, db, role):
    client, account = api
    account["role"] = role
    owned = save(db)
    save(db, user_id=8)
    response = client.get("/api/v1/notifications?userId=8")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(owned)]


def test_mark_read_persists_and_retries_keep_first_timestamp(api, db):
    from app.models import Notification

    client, _ = api
    notification_id = save(db)
    path = f"/api/v1/notifications/{notification_id}/read"
    first = client.patch(path)
    assert first.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    assert first.json()["readAt"] is not None
    assert client.patch(path).json() == first.json()
    assert client.get("/api/v1/notifications").json()["items"][0] == first.json()
    with Session(db.get_bind()) as restarted:
        assert restarted.get(Notification, notification_id).read_at is not None


def test_mark_read_preserves_an_older_read_timestamp(api, db):
    client, _ = api
    notification_id = save(db, read_at=CREATED + timedelta(minutes=1))
    response = client.patch(f"/api/v1/notifications/{notification_id}/read")
    assert response.status_code == 200
    assert response.json()["readAt"] == "2020-01-06T14:01:00Z"


def test_failed_commit_rolls_back_and_hides_internal_details(api, db, monkeypatch):
    from app.models import Notification

    client, _ = api
    notification_id = save(db)

    def fail_commit():
        raise RuntimeError("private database details")

    monkeypatch.setattr(db, "commit", fail_commit)
    response = client.patch(f"/api/v1/notifications/{notification_id}/read")
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "INTERNAL_ERROR"
    assert "private database details" not in response.text
    with Session(db.get_bind()) as restarted:
        assert restarted.get(Notification, notification_id).read_at is None


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_other_owner_and_missing_ids_return_same_not_found(api, db, role):
    from app.models import Notification

    client, account = api
    account["role"] = role
    foreign_id = save(db, user_id=8)
    foreign = client.patch(f"/api/v1/notifications/{foreign_id}/read")
    missing = client.patch("/api/v1/notifications/99999/read")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["detail"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert foreign.headers["cache-control"] == "no-store"
    with Session(db.get_bind()) as restarted:
        assert restarted.get(Notification, foreign_id).read_at is None


@pytest.mark.parametrize("query", [
    "limit=0", "limit=101", "limit=abc", "offset=-1", "offset=9223372036854775808",
])
def test_invalid_pagination_is_rejected(api, query):
    client, _ = api
    response = client.get("/api/v1/notifications?" + query)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("notification_id", ["0", "-1", "abc", "9223372036854775808"])
def test_invalid_notification_ids_are_rejected(api, notification_id):
    client, _ = api
    response = client.patch(f"/api/v1/notifications/{notification_id}/read")
    assert response.status_code == 422


@pytest.mark.parametrize("method,path", [
    ("get", "/api/v1/notifications"), ("patch", "/api/v1/notifications/1/read"),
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
    ("get", "/api/v1/notifications"), ("patch", "/api/v1/notifications/1/read"),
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


def test_concurrent_mark_read_requests_preserve_one_timestamp(db):
    from app.modules.notifications.service import mark_notification_read

    notification_id = save(db)
    barrier = Barrier(2)
    engine = db.get_bind()

    def read_once():
        with Session(engine) as session:
            barrier.wait(timeout=5)
            return mark_notification_read(session, 7, notification_id).read_at

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: read_once(), range(2)))
    assert results[0] is not None
    assert results[0] == results[1]
