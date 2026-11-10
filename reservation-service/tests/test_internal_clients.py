"""Background calls cannot turn unverifiable outcomes into eligibility or release."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import Settings
from app.internal_clients import (
    acknowledge_queue_offer, fetch_internal_account, fetch_internal_resource, select_queue_entry,
)

BACKEND_TOKEN = "backend-read-test-" + "a" * 32
WAITLIST_TOKEN = "waitlist-queue-test-" + "b" * 32
OPERATION = UUID("06656902-8cc1-4bd7-b61c-5262df91e0bd")
START = datetime(2030, 1, 1, 14, tzinfo=UTC)
END = START + timedelta(hours=1)


@pytest.fixture
def settings():
    return Settings(
        _env_file=None, database_url="postgresql+psycopg://unused:unused@localhost/unused",
        backend_api_url="http://backend:8000", waitlist_api_url="http://waitlist:8001",
        backend_internal_token=BACKEND_TOKEN, waitlist_internal_token=WAITLIST_TOKEN,
        backend_timeout_seconds=3, waitlist_timeout_seconds=4,
    )


def selection(entry=True):
    return {"operationId": str(OPERATION), "entry": {
        "id": "42", "userId": "7", "resourceId": "11",
        "desiredStart": START.isoformat(), "desiredEnd": END.isoformat(),
    } if entry else None}


def assert_retryable(error):
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "INTERNAL_DEPENDENCY_UNAVAILABLE"
    assert error.value.detail["retryable"] is True
    assert error.value.headers["Retry-After"] == "5"
    assert "WWW-Authenticate" not in error.value.headers
    assert BACKEND_TOKEN not in str(error.value.detail)
    assert WAITLIST_TOKEN not in str(error.value.detail)


def test_credentials_are_bound_to_the_receiver_and_timeout(settings):
    def handler(request):
        if request.url.host == "backend":
            assert request.headers["Authorization"] == f"Service {BACKEND_TOKEN}"
            assert set(request.extensions["timeout"].values()) == {3.0}
            return httpx.Response(200, json={"id": "7", "role": "student", "status": "SUSPENDED"})
        assert request.url == "http://waitlist:8001/api/v1/internal/waitlists/select"
        assert request.headers["Authorization"] == f"Service {WAITLIST_TOKEN}"
        assert set(request.extensions["timeout"].values()) == {4.0}
        assert json.loads(request.content) == {
            "operationId": str(OPERATION), "resourceId": "11",
            "desiredStart": START.isoformat(), "desiredEnd": END.isoformat(),
            "excludedEntryIds": ["9"],
        }
        return httpx.Response(200, json=selection())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert fetch_internal_account(7, client, settings).status == "SUSPENDED"
        entry = select_queue_entry(OPERATION, 11, START, END, client, settings,
                                   excluded_entry_ids=(9,))
        assert entry.id == "42"


def test_resource_snapshot_preserves_unavailable_state(settings):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json={"id": "11", "kind": "EQUIPMENT", "status": "MAINTENANCE"},
    ))) as client:
        resource = fetch_internal_resource(11, client, settings)
    assert resource.status == "MAINTENANCE"


@pytest.mark.parametrize("function,record_id,code", [
    (fetch_internal_account, 7, "ACCOUNT_NOT_FOUND"),
    (fetch_internal_resource, 11, "RESOURCE_NOT_FOUND"),
])
def test_only_verified_record_missing_is_none(settings, function, record_id, code):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        404, json={"detail": {"code": code}},
    ))) as client:
        assert function(record_id, client, settings) is None


@pytest.mark.parametrize("status,payload", [
    (401, {"detail": {"code": "INVALID_SERVICE_CREDENTIAL"}}),
    (403, {}), (404, {}), (429, {}), (500, {}), (503, {}),
    (200, []), (200, {"id": "8", "role": "student", "status": "ACTIVE"}),
    (200, {"id": "7", "role": "student", "status": "UNKNOWN"}),
    (200, {"id": "7", "role": "student"}),
])
def test_unverified_account_outcomes_are_retryable(settings, status, payload):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        status, json=payload,
    ))) as client:
        with pytest.raises(HTTPException) as error:
            fetch_internal_account(7, client, settings)
    assert_retryable(error)


@pytest.mark.parametrize("error_type", [httpx.ReadTimeout, httpx.ConnectError])
def test_transport_failure_does_not_imply_empty_queue(settings, error_type):
    def handler(request):
        raise error_type("private dependency details", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPException) as error:
            select_queue_entry(OPERATION, 11, START, END, client, settings)
    assert_retryable(error)


def test_redirect_does_not_forward_service_secret(settings):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(307, headers={"Location": "https://other.example/"}, json={})

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        with pytest.raises(HTTPException) as error:
            fetch_internal_account(7, client, settings)
    assert len(calls) == 1
    assert_retryable(error)


def test_invalid_json_is_retryable(settings):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, text="private not-json response",
    ))) as client:
        with pytest.raises(HTTPException) as error:
            fetch_internal_account(7, client, settings)
    assert_retryable(error)


def test_only_correlated_explicit_null_is_an_empty_queue(settings):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json=selection(False),
    ))) as client:
        assert select_queue_entry(OPERATION, 11, START, END, client, settings) is None


@pytest.mark.parametrize("payload", [
    {}, {"operationId": str(OPERATION)}, {"operationId": "wrong", "entry": None},
    {"operationId": str(OPERATION), "entry": {"id": "42", "userId": True}},
    {"operationId": str(OPERATION), "entry": False},
])
def test_malformed_queue_response_is_never_empty(settings, payload):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json=payload,
    ))) as client:
        with pytest.raises(HTTPException) as error:
            select_queue_entry(OPERATION, 11, START, END, client, settings)
    assert_retryable(error)


@pytest.mark.parametrize("field,value", [
    ("resourceId", "12"), ("desiredStart", END.isoformat()),
    ("desiredEnd", START.isoformat()), ("id", "0"), ("id", "9223372036854775808"),
    ("userId", 7), ("desiredStart", "2030-01-01T14:00:00"),
])
def test_selection_cannot_cross_queues_or_accept_bad_identity(settings, field, value):
    payload = selection()
    payload["entry"][field] = value
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json=payload,
    ))) as client:
        with pytest.raises(HTTPException) as error:
            select_queue_entry(OPERATION, 11, START, END, client, settings)
    assert_retryable(error)


def test_excluded_entry_is_not_accepted(settings):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json=selection(),
    ))) as client:
        with pytest.raises(HTTPException) as error:
            select_queue_entry(OPERATION, 11, START, END, client, settings,
                               excluded_entry_ids=(42,))
    assert_retryable(error)


def test_selection_uses_instants_across_the_repeated_daylight_saving_hour(settings):
    zone = ZoneInfo("America/Chicago")
    start = datetime(2030, 11, 3, 1, 45, tzinfo=zone, fold=0)
    end = datetime(2030, 11, 3, 1, 15, tzinfo=zone, fold=1)
    utc_start, utc_end = start.astimezone(UTC), end.astimezone(UTC)
    assert utc_end - utc_start == timedelta(minutes=30)

    def handler(request):
        body = json.loads(request.content)
        assert body["desiredStart"] == utc_start.isoformat()
        assert body["desiredEnd"] == utc_end.isoformat()
        return httpx.Response(200, json={"operationId": str(OPERATION), "entry": {
            "id": "42", "userId": "7", "resourceId": "11",
            "desiredStart": start.isoformat(), "desiredEnd": end.isoformat(),
        }})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        entry = select_queue_entry(OPERATION, 11, start, end, client, settings)
    assert entry.desired_start == utc_start
    assert entry.desired_end == utc_end


def test_selection_rejects_reversed_instants_even_if_local_wall_times_are_ordered(settings):
    zone = ZoneInfo("America/Chicago")
    start = datetime(2030, 11, 3, 1, 15, tzinfo=zone, fold=1)
    end = datetime(2030, 11, 3, 1, 45, tzinfo=zone, fold=0)
    assert end.astimezone(UTC) < start.astimezone(UTC)

    def handler(request):
        pytest.fail("An interval with reversed instants must not be sent")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="ordered interval"):
            select_queue_entry(OPERATION, 11, start, end, client, settings)


def test_acknowledgment_preserves_operation_on_retry_and_requires_match(settings):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        assert request.url.path == "/api/v1/internal/waitlists/acknowledge"
        return httpx.Response(200, json={
            "operationId": str(OPERATION), "entryId": "42", "offerId": "73", "status": "OFFERED",
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for _ in range(2):
            assert acknowledge_queue_offer(OPERATION, 42, 73, client, settings).status == "OFFERED"
    assert requests == [{"operationId": str(OPERATION), "entryId": "42", "offerId": "73"}] * 2


@pytest.mark.parametrize("field,value", [
    ("operationId", "wrong"), ("entryId", "43"), ("offerId", "74"), ("status", "CLAIMED"),
])
def test_acknowledgment_must_match_the_operation(settings, field, value):
    payload = {"operationId": str(OPERATION), "entryId": "42", "offerId": "73",
               "status": "OFFERED", field: value}
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json=payload,
    ))) as client:
        with pytest.raises(HTTPException) as error:
            acknowledge_queue_offer(OPERATION, 42, 73, client, settings)
    assert_retryable(error)


@pytest.mark.parametrize("operation", ["select", "acknowledge"])
@pytest.mark.parametrize("code", ["OPERATION_CONFLICT", "WAITLIST_ENTRY_NOT_ACTIVE"])
def test_queue_conflicts_are_explicit_and_not_automatically_retried(settings, code, operation):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(409, json={"detail": {"code": code, "message": WAITLIST_TOKEN}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPException) as error:
            if operation == "select":
                select_queue_entry(OPERATION, 11, START, END, client, settings)
            else:
                acknowledge_queue_offer(OPERATION, 42, 73, client, settings)
    assert len(calls) == 1
    assert error.value.status_code == 409
    assert error.value.detail["code"] == code
    assert WAITLIST_TOKEN not in str(error.value.detail)


@pytest.mark.parametrize("operation", ["select", "acknowledge"])
@pytest.mark.parametrize("code", [[], {}, ["OPERATION_CONFLICT"], {"code": "OPERATION_CONFLICT"},
                                  None, 409, "UNKNOWN_CONFLICT"])
def test_malformed_queue_conflict_codes_are_retryable(settings, code, operation):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(409, json={"detail": {"code": code}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPException) as error:
            if operation == "select":
                select_queue_entry(OPERATION, 11, START, END, client, settings)
            else:
                acknowledge_queue_offer(OPERATION, 42, 73, client, settings)
    assert_retryable(error)
    assert len(calls) == 1


def test_unconfigured_client_does_not_make_a_request(settings):
    settings.backend_internal_token = None

    def handler(request):
        pytest.fail("Unconfigured credential must fail before sending HTTP")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPException) as error:
            fetch_internal_account(7, client, settings)
    assert_retryable(error)


@pytest.mark.parametrize("field,value", [
    ("backend_internal_token", "short"), ("waitlist_internal_token", "x" * 129),
    ("waitlist_api_url", "http://user:password@waitlist:8001"),
    ("waitlist_api_url", "http://waitlist:8001/private"),
    ("waitlist_api_url", "http://waitlist:8001?debug"),
    ("waitlist_timeout_seconds", 0), ("waitlist_timeout_seconds", 31),
    ("waitlist_timeout_seconds", float("nan")),
    ("waitlist_timeout_seconds", float("inf")),
])
def test_invalid_background_configuration_fails_validation(settings, field, value):
    values = settings.model_dump()
    values[field] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_shared_receiver_credential_is_rejected_and_settings_hide_secrets(settings):
    values = settings.model_dump()
    values["waitlist_internal_token"] = BACKEND_TOKEN
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **values)
    assert BACKEND_TOKEN not in str(error.value)
    assert BACKEND_TOKEN not in repr(settings)
    assert WAITLIST_TOKEN not in settings.model_dump_json()
