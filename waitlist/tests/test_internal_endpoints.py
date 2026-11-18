"""Internal HTTP contracts with actual service authentication and PostgreSQL."""

from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.main import app
from app.models import WaitlistEntry, WaitlistOperation
from app.repository import get_entry_for_update
from test_internal_selection import seed_waiters
from test_storage import END, START, storage_database  # noqa: F401 (shared fixture)

SELECT = "/api/v1/internal/waitlists/select"
ACKNOWLEDGE = "/api/v1/internal/waitlists/acknowledge"
TOKEN = "waitlist-endpoint-test-" + "a" * 32
BACKEND_TOKEN = "backend-endpoint-test-" + "b" * 32
HEADERS = {"Authorization": f"Service {TOKEN}"}
STUDENT_HEADERS = {"Authorization": "Bearer student-token"}
ASYNC_CLIENT = httpx.AsyncClient


@pytest.fixture
def api(storage_database, monkeypatch):  # noqa: F811 (pytest fixture dependency)
    database, _ = storage_database
    with database.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_operations, waitlist_entries RESTART IDENTITY"))
    seed_waiters(database)
    monkeypatch.setenv("WAITLIST_INTERNAL_TOKEN", TOKEN)
    settings = Settings(_env_file=None)
    assert settings.internal_token.get_secret_value() == TOKEN
    backend_requests = []

    def backend(request):
        # Only public student authentication needs an external account lookup.
        backend_requests.append(request)
        assert request.url.path == "/api/v1/users/me"
        if request.headers.get("Authorization") == STUDENT_HEADERS["Authorization"]:
            return httpx.Response(200, json={"id": "1", "role": "student"})
        return httpx.Response(401, json={"detail": "Invalid user token"})

    def client_factory(**kwargs):
        return ASYNC_CLIENT(transport=httpx.MockTransport(backend), **kwargs)

    def sessions():
        with Session(database) as session:
            session.execute(text("SET LOCAL lock_timeout = '250ms'"))
            yield session

    monkeypatch.setattr("app.auth.get_settings", lambda: settings)
    monkeypatch.setattr("app.auth.httpx.AsyncClient", client_factory)
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = sessions
    try:
        with TestClient(app) as client:
            yield {
                "client": client, "database": database, "backend_requests": backend_requests,
                "select": {
                    "operationId": str(uuid4()), "resourceId": "11",
                    "desiredStart": START.isoformat(), "desiredEnd": END.isoformat(),
                    "excludedEntryIds": [],
                },
            }
    finally:
        app.dependency_overrides = previous


def acknowledgment(api, entry_id="1", offer_id="73"):
    return {
        "operationId": api["select"]["operationId"], "entryId": entry_id, "offerId": offer_id,
    }


def snapshot(api):
    with api["database"].connect() as connection:
        return (
            list(connection.execute(select(WaitlistEntry.__table__).order_by(WaitlistEntry.id))),
            list(connection.execute(select(WaitlistOperation.__table__).order_by(
                WaitlistOperation.operation_type, WaitlistOperation.operation_id,
            ))),
        )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code
    assert isinstance(detail["message"], str) and isinstance(detail["fieldErrors"], list)
    assert response.headers["Cache-Control"] == "no-store"
    assert TOKEN not in response.text


@pytest.mark.parametrize("path", [SELECT, ACKNOWLEDGE, "/api/v1/internal/waitlists/claim"])
@pytest.mark.parametrize("authorization", [
    None, "Service incorrect-credential", "Bearer student-token", f"Bearer {TOKEN}",
    f"Service {BACKEND_TOKEN}", "Service", f"Service  {TOKEN}", f"Service {TOKEN} extra",
])
def test_internal_endpoints_reject_missing_or_wrong_credentials(api, path, authorization):
    before = snapshot(api)
    body = api["select"] if path == SELECT else acknowledgment(api)
    headers = {} if authorization is None else {"Authorization": authorization}

    response = api["client"].post(path, json=body, headers=headers)

    assert_error(response, 401, "INVALID_SERVICE_CREDENTIAL")
    assert response.headers["WWW-Authenticate"] == "Service"
    assert snapshot(api) == before
    assert api["backend_requests"] == []


@pytest.mark.parametrize("path", [SELECT, ACKNOWLEDGE])
def test_duplicate_authorization_headers_are_rejected(api, path):
    before = snapshot(api)
    body = api["select"] if path == SELECT else acknowledgment(api)
    response = api["client"].post(path, json=body, headers=[
        ("Authorization", f"Service {TOKEN}"), ("Authorization", f"Service {TOKEN}"),
    ])

    assert_error(response, 401, "INVALID_SERVICE_CREDENTIAL")
    assert snapshot(api) == before


def test_correct_service_credential_selects_and_acknowledges_over_http(api):
    selected = api["client"].post(SELECT, json=api["select"], headers=HEADERS)
    assert selected.status_code == 200, selected.text
    assert selected.headers["Cache-Control"] == "no-store"
    result = selected.json()
    assert set(result) == {"operationId", "entry"}
    assert result["operationId"] == api["select"]["operationId"]
    candidate = result["entry"]
    assert set(candidate) == {"id", "userId", "resourceId", "desiredStart", "desiredEnd"}
    assert (candidate["id"], candidate["userId"], candidate["resourceId"]) == ("1", "1", "11")
    assert datetime.fromisoformat(candidate["desiredStart"]) == START
    assert datetime.fromisoformat(candidate["desiredEnd"]) == END

    response = api["client"].post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)

    assert response.status_code == 200, response.text
    assert response.json() == {**acknowledgment(api), "status": "OFFERED"}
    assert response.headers["Cache-Control"] == "no-store"
    with Session(api["database"]) as session:
        assert session.get(WaitlistEntry, 1).status == "OFFERED"
        saved = session.get(WaitlistOperation, ("ACKNOWLEDGE", UUID(api["select"]["operationId"])))
        assert saved.response_payload == response.json()
    assert api["backend_requests"] == []


def test_empty_selection_returns_explicit_null_over_http(api):
    body = {**api["select"], "excludedEntryIds": ["1", "2"]}
    response = api["client"].post(SELECT, json=body, headers=HEADERS)

    assert response.status_code == 200
    assert response.json() == {"operationId": body["operationId"], "entry": None}


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/v1/waitlist/me"), ("GET", "/api/v1/waitlists"),
    ("POST", "/api/v1/waitlists"), ("DELETE", "/api/v1/waitlists/1"),
])
@pytest.mark.parametrize("scheme", ["Service", "Bearer"])
def test_service_credential_cannot_open_public_student_endpoints(api, method, path, scheme):
    before = snapshot(api)
    body = {"resourceId": 11, "desiredStart": START.isoformat(), "desiredEnd": END.isoformat()}

    response = api["client"].request(
        method, path, json=body if method == "POST" else None,
        headers={"Authorization": f"{scheme} {TOKEN}"},
    )

    assert response.status_code == 401
    assert snapshot(api) == before
    assert TOKEN not in response.text


def test_selection_and_acknowledgment_retries_over_http_do_not_repeat_changes(api):
    client = api["client"]
    first = client.post(SELECT, json=api["select"], headers=HEADERS)
    before = snapshot(api)
    repeated = client.post(SELECT, json=api["select"], headers=HEADERS)
    assert repeated.status_code == 200 and repeated.json() == first.json()
    assert snapshot(api) == before

    first = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)
    before = snapshot(api)
    repeated = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)
    assert repeated.status_code == 200 and repeated.json() == first.json()
    assert snapshot(api) == before


@pytest.mark.parametrize("path", [SELECT, ACKNOWLEDGE])
def test_reusing_operation_id_with_changed_inputs_returns_http_conflict(api, path):
    client = api["client"]
    assert client.post(SELECT, json=api["select"], headers=HEADERS).status_code == 200
    if path == ACKNOWLEDGE:
        assert client.post(path, json=acknowledgment(api), headers=HEADERS).status_code == 200
    before = snapshot(api)
    body = ({**api["select"], "resourceId": "12"} if path == SELECT
            else acknowledgment(api, offer_id="74"))

    response = client.post(path, json=body, headers=HEADERS)

    assert_error(response, 409, "OPERATION_CONFLICT")
    assert snapshot(api) == before


def test_public_leave_before_acknowledgment_returns_repeatable_http_conflicts(api):
    client = api["client"]
    assert client.post(SELECT, json=api["select"], headers=HEADERS).status_code == 200
    left = client.delete("/api/v1/waitlists/1", headers=STUDENT_HEADERS)
    assert left.status_code == 200 and left.json()["status"] == "CANCELLED"

    first = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)
    before = snapshot(api)
    repeated = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)
    selected = client.post(SELECT, json=api["select"], headers=HEADERS)

    for response in (first, repeated, selected):
        assert_error(response, 409, "WAITLIST_ENTRY_NOT_ACTIVE")
    assert repeated.json() == first.json()
    assert snapshot(api) == before


def test_public_leave_after_acknowledgment_does_not_get_undone_by_retry(api, monkeypatch):
    monkeypatch.setattr("app.router.request_offer_leave", lambda *_: "LEAVE_RECORDED")
    client = api["client"]
    assert client.post(SELECT, json=api["select"], headers=HEADERS).status_code == 200
    first = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)
    assert first.status_code == 200
    assert client.delete("/api/v1/waitlists/1", headers=STUDENT_HEADERS).status_code == 200
    before = snapshot(api)

    repeated = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)

    assert repeated.status_code == 200 and repeated.json() == first.json()
    assert snapshot(api) == before
    with Session(api["database"]) as session:
        assert session.get(WaitlistEntry, 1).status == "CANCELLED"


def test_claim_endpoint_replays_without_changing_original_acknowledgment(api):
    client = api["client"]
    assert client.post(SELECT, json=api["select"], headers=HEADERS).status_code == 200
    original = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS).json()
    path = "/api/v1/internal/waitlists/claim"
    first = client.post(path, json=acknowledgment(api), headers=HEADERS)
    assert first.status_code == 200, first.text
    assert first.json() == {**acknowledgment(api), "status": "CLAIMED"}
    before = snapshot(api)
    repeated = client.post(path, json=acknowledgment(api), headers=HEADERS)
    assert repeated.status_code == 200 and repeated.json() == first.json()
    assert snapshot(api) == before
    assert client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS).json() == original
    assert first.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("path,changes", [
    (SELECT, {"resourceId": 11}), (SELECT, {"resourceId": "01"}),
    (SELECT, {"excludedEntryIds": [1]}), (SELECT, {"desiredStart": "2030-01-06T14:00:00"}),
    (SELECT, {"operationId": "invalid"}), (SELECT, {"token": TOKEN}),
    (ACKNOWLEDGE, {"entryId": 1}), (ACKNOWLEDGE, {"offerId": "0"}),
    (ACKNOWLEDGE, {"offerId": "9223372036854775808"}), (ACKNOWLEDGE, {"token": TOKEN}),
    ("/api/v1/internal/waitlists/claim", {"entryId": 1}),
    ("/api/v1/internal/waitlists/claim", {"operationId": "invalid"}),
    ("/api/v1/internal/waitlists/claim", {"offerId": "9223372036854775808"}),
    ("/api/v1/internal/waitlists/claim", {"extra": "invalid"}),
])
def test_invalid_http_payloads_are_redacted_without_database_changes(api, path, changes):
    before = snapshot(api)
    body = api["select"] if path == SELECT else acknowledgment(api)

    response = api["client"].post(path, json={**body, **changes}, headers=HEADERS)

    assert_error(response, 422, "VALIDATION_ERROR")
    assert snapshot(api) == before


def test_database_lock_failure_is_retryable_over_http(api):
    client = api["client"]
    assert client.post(SELECT, json=api["select"], headers=HEADERS).status_code == 200
    before = snapshot(api)
    with Session(api["database"]) as holder:
        get_entry_for_update(holder, 1)
        response = client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS)

    assert_error(response, 503, "WAITLIST_STORAGE_UNAVAILABLE")
    assert response.json()["detail"]["retryable"] is True
    assert response.headers["Retry-After"] == "5"
    assert snapshot(api) == before
    assert client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS).status_code == 200
