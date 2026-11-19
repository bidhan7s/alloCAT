"""Exercise actual authentication and join validation with bounded HTTP fakes."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.database import get_db
from app.main import app
from app.schemas import WaitlistItem

CLIENT = httpx.AsyncClient
PATH = "/api/v1/waitlists"
HEADERS = {"Authorization": "Bearer student-token"}


@pytest.fixture
def api(monkeypatch):
    start = datetime.now(UTC) + timedelta(days=1)
    state = {
        "body": {"resourceId": 11, "desiredStart": start.isoformat(),
                 "desiredEnd": (start + timedelta(hours=1)).isoformat()},
        "identity": {"id": "17", "role": "student"},
        "resource": {"id": "11", "status": "ACTIVE", "kind": "ROOM"},
        "rules": {"minimumDurationMinutes": 15, "maximumDurationMinutes": 120, "advanceDays": 7},
        "available": False,
        "requests": [],
        "overrides": {},
        "db": Mock(spec=Session),
        "clients": [],
    }

    def handler(request):
        state["requests"].append(request)
        assert request.headers["Authorization"] == "Bearer student-token"
        if request.url.path in state["overrides"]:
            value = state["overrides"][request.url.path]
            if isinstance(value, Exception):
                raise value
            return value
        if request.url.path == "/api/v1/users/me":
            return httpx.Response(200, json=state["identity"])
        if request.url.path == "/api/v1/resources/11":
            return httpx.Response(200, json=state["resource"])
        if request.url.path == "/api/v1/reservations/booking-rules":
            return httpx.Response(200, json=state["rules"])
        if request.url.path == "/api/v1/reservations/availability":
            import json
            body = json.loads(request.content)
            assert body["resourceIds"] == [11]
            return httpx.Response(200, json={
                "startTime": body["startTime"], "endTime": body["endTime"],
                "items": [{"resourceId": "11", "isAvailable": state["available"]}],
            })
        raise AssertionError(f"Unexpected dependency request: {request.url.path}")

    def client_factory(**kwargs):
        client = CLIENT(transport=httpx.MockTransport(handler), **kwargs)
        state["clients"].append(client)
        return client

    settings = Settings(_env_file=None)
    monkeypatch.setattr("app.auth.get_settings", lambda: settings)
    monkeypatch.setattr("app.auth.httpx.AsyncClient", client_factory)
    from app.config import get_settings
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: state["db"]
    try:
        with TestClient(app) as client:
            state["client"] = client
            yield state
    finally:
        app.dependency_overrides = previous


def join(api, **changes):
    return api["client"].post(PATH, json={**api["body"], **changes}, headers=HEADERS)


def assert_rejected(api, response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code
    assert response.headers["Cache-Control"] == "no-store"
    api["db"].add.assert_not_called()
    api["db"].commit.assert_not_called()


@pytest.mark.parametrize("method,path", [("post", PATH), ("get", PATH), ("delete", PATH + "/1")])
def test_every_endpoint_requires_authentication(api, method, path):
    response = api["client"].request(method, path, json=api["body"] if method == "post" else None)
    assert_rejected(api, response, 401, "AUTHENTICATION_REQUIRED")
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert not api["requests"]


@pytest.mark.parametrize("identity", [
    {"id": "17", "role": "administrator"},
    {"id": "0", "role": "student"},
    {"id": "017", "role": "student"},
    {"id": "9223372036854775808", "role": "student"},
    {"id": 17, "role": "student"},
])
def test_invalid_identity_never_inserts(api, identity):
    api["identity"] = identity
    if identity["role"] == "administrator":
        assert_rejected(api, join(api), 403, "STUDENT_ROLE_REQUIRED")
    else:
        assert_rejected(api, join(api), 503, "ACCOUNT_CHECK_UNAVAILABLE")


@pytest.mark.parametrize("changes", [
    {"resourceId": True}, {"resourceId": "11"}, {"resourceId": 11.0},
    {"resourceId": 0}, {"resourceId": 9223372036854775808},
    {"desiredStart": 1893938400}, {"desiredStart": "2030-01-06T14:00:00"},
    {"desiredStart": "0001-01-01T00:00:00+14:00"},
    {"desiredEnd": "9999-12-31T23:59:59-14:00"},
    {"desiredEnd": None}, {"userId": "99"}, {"status": "OFFERED"},
    {"position": 1}, {"desired_start": "2030-01-06T14:00:00Z"},
])
def test_strict_request_shape_and_no_owner_or_state_injection(api, changes):
    assert_rejected(api, join(api, **changes), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("status", ["DISABLED", "MAINTENANCE", "RETIRED"])
def test_inactive_resource_cannot_be_waitlisted(api, status):
    api["resource"]["status"] = status
    assert_rejected(api, join(api), 409, "RESOURCE_UNAVAILABLE")


def test_confirmed_missing_resource(api):
    api["overrides"]["/api/v1/resources/11"] = httpx.Response(
        404, json={"detail": {"code": "RESOURCE_NOT_FOUND"}},
    )
    assert_rejected(api, join(api), 404, "RESOURCE_NOT_FOUND")


@pytest.mark.parametrize("path,code", [
    ("/api/v1/users/me", "ACCOUNT_CHECK_UNAVAILABLE"),
    ("/api/v1/resources/11", "RESOURCE_SERVICE_UNAVAILABLE"),
    ("/api/v1/reservations/booking-rules", "BOOKING_RULES_UNAVAILABLE"),
    ("/api/v1/reservations/availability", "AVAILABILITY_CHECK_UNAVAILABLE"),
])
@pytest.mark.parametrize("response", [
    httpx.Response(503), httpx.Response(302, headers={"Location": "https://example.com"}),
    httpx.Response(200, text="invalid JSON"), httpx.Response(200, json={}),
    httpx.ConnectError("unavailable"), httpx.ReadTimeout("timeout"),
])
def test_dependency_failures_are_retryable_without_an_insert(api, path, code, response):
    api["overrides"][path] = response
    result = join(api)
    assert_rejected(api, result, 503, code)
    assert result.json()["detail"]["retryable"] is True
    assert result.headers["Retry-After"] == "5"
    assert all(client.is_closed for client in api["clients"])


@pytest.mark.parametrize("path", [
    "/api/v1/users/me", "/api/v1/resources/11", "/api/v1/reservations/booking-rules",
    "/api/v1/reservations/availability",
])
def test_expired_or_suspended_account_reported_by_any_service(api, path):
    api["overrides"][path] = httpx.Response(401)
    response = join(api)
    assert_rejected(api, response, 401, "INVALID_OR_INACTIVE_ACCOUNT")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_available_interval_is_rejected(api):
    api["available"] = True
    assert_rejected(api, join(api), 409, "RESOURCE_ALREADY_AVAILABLE")


@pytest.mark.parametrize("minutes,days,code", [
    (0, 1, "INVALID_TIME_RANGE"), (-1, 1, "INVALID_TIME_RANGE"),
    (60, -1, "INVALID_TIME_RANGE"), (14, 1, "DURATION_OUT_OF_RANGE"),
    (121, 1, "DURATION_OUT_OF_RANGE"), (60, 8, "OUTSIDE_BOOKING_WINDOW"),
])
def test_booking_time_limits(api, minutes, days, code):
    start = datetime.now(UTC) + timedelta(days=days)
    result = join(api, desiredStart=start.isoformat(),
                  desiredEnd=(start + timedelta(minutes=minutes)).isoformat())
    assert_rejected(api, result, 422, code)
    assert not any(r.url.path.endswith("/availability") for r in api["requests"])


def test_limits_come_from_reservation_service_configuration(api):
    api["rules"] = {"minimumDurationMinutes": 15, "maximumDurationMinutes": 30, "advanceDays": 1}
    assert_rejected(api, join(api), 422, "DURATION_OUT_OF_RANGE")


@pytest.mark.parametrize("items", [
    [], [{"resourceId": "12", "isAvailable": False}],
    [{"resourceId": "11", "isAvailable": "false"}],
    [{"resourceId": "11", "isAvailable": 0}],
    [{"resourceId": 11, "isAvailable": False}],
    [{"resourceId": "11", "isAvailable": False}] * 2,
])
def test_availability_requires_exact_resource_and_strict_boolean(api, items):
    body = api["body"]
    api["overrides"]["/api/v1/reservations/availability"] = httpx.Response(200, json={
        "startTime": body["desiredStart"], "endTime": body["desiredEnd"], "items": items,
    })
    assert_rejected(api, join(api), 503, "AVAILABILITY_CHECK_UNAVAILABLE")


def test_availability_must_echo_the_requested_interval(api):
    api["overrides"]["/api/v1/reservations/availability"] = httpx.Response(200, json={
        "startTime": "2030-01-06T14:00:00Z", "endTime": "2030-01-06T15:00:00Z",
        "items": [{"resourceId": "11", "isAvailable": False}],
    })
    assert_rejected(api, join(api), 503, "AVAILABILITY_CHECK_UNAVAILABLE")


@pytest.mark.parametrize("field,value", [
    ("startTime", "0001-01-01T00:00:00+14:00"),
    ("endTime", "9999-12-31T23:59:59-14:00"),
])
def test_availability_utc_overflow_is_a_retryable_dependency_failure(api, field, value):
    body = api["body"]
    response_body = {
        "startTime": body["desiredStart"], "endTime": body["desiredEnd"],
        "items": [{"resourceId": "11", "isAvailable": False}],
        field: value,
    }
    api["overrides"]["/api/v1/reservations/availability"] = httpx.Response(200, json=response_body)
    response = join(api)
    assert_rejected(api, response, 503, "AVAILABILITY_CHECK_UNAVAILABLE")
    assert response.json()["detail"]["retryable"] is True
    assert response.headers["Retry-After"] == "5"


@pytest.mark.parametrize("rules", [
    {"minimumDurationMinutes": 15, "maximumDurationMinutes": 10, "advanceDays": 7},
    {"minimumDurationMinutes": 15, "maximumDurationMinutes": "120", "advanceDays": 7},
    {"minimumDurationMinutes": 15, "maximumDurationMinutes": 120, "advanceDays": True},
])
def test_malformed_policy_is_a_dependency_failure(api, rules):
    api["rules"] = rules
    assert_rejected(api, join(api), 503, "BOOKING_RULES_UNAVAILABLE")


def test_resource_id_must_match_requested_resource(api):
    api["resource"]["id"] = "12"
    assert_rejected(api, join(api), 503, "RESOURCE_SERVICE_UNAVAILABLE")


def test_verified_join_passes_trusted_owner_and_normalized_interval(api, monkeypatch):
    captured = []

    def save(db, user_id, data):
        captured.append((db, user_id, data))
        return WaitlistItem(
            id="1", resource_id="11", desired_start=data.desired_start,
            desired_end=data.desired_end, status="WAITING", created_at=datetime.now(UTC), position=2,
        )

    monkeypatch.setattr("app.router.join_waitlist", save)
    response = join(api)
    assert response.status_code == 201, response.text
    assert response.json()["position"] == 2
    assert captured[0][1] == 17
    assert captured[0][2].desired_start.tzinfo == UTC
    assert len(api["requests"]) == 4
    assert all(client.is_closed for client in api["clients"])
    assert all(r.method == "GET" or r.url.path.endswith("/availability") for r in api["requests"])


def test_storage_outage_uses_retryable_error(api):
    api["db"].execute.side_effect = OperationalError("private SQL", {}, Exception("private data"))
    response = api["client"].get(PATH, headers=HEADERS)
    assert_rejected(api, response, 503, "WAITLIST_STORAGE_UNAVAILABLE")
    assert response.headers["Retry-After"] == "5"
    assert "private" not in response.text


def test_unexpected_error_keeps_shared_envelope_without_private_data(api):
    api["db"].execute.side_effect = RuntimeError("private data")
    response = api["client"].get(PATH, headers=HEADERS)
    assert_rejected(api, response, 500, "INTERNAL_ERROR")
    assert "private" not in response.text


@pytest.mark.parametrize("status", ["CLAIMED", "OFFER_EXPIRED", "CANCELLED"])
def test_public_terminal_items_serialize_without_active_positions(api, monkeypatch, status):
    from app.schemas import PersonalWaitlist

    item = WaitlistItem(
        id="1", resource_id="11", desired_start=datetime.now(UTC),
        desired_end=datetime.now(UTC) + timedelta(hours=1), status=status,
        created_at=datetime.now(UTC), position=3,
    )
    monkeypatch.setattr("app.router.list_personal", lambda *_: PersonalWaitlist(items=[item]))
    response = api["client"].get(PATH, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["items"][0]["status"] == status
    assert response.json()["items"][0]["position"] is None
