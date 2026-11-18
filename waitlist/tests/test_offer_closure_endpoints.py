"""Authenticated terminal receiver routes against PostgreSQL."""
# ruff: noqa: F811 -- pytest's imported shared fixture

from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.repository import get_entry_for_update
from test_internal_endpoints import (  # noqa: F401
    ACKNOWLEDGE, HEADERS, SELECT, TOKEN, acknowledgment, api, assert_error, snapshot,
)
from test_storage import storage_database  # noqa: F401

CLOSE = "/api/v1/internal/waitlists/close-offer"
STATE = "/api/v1/internal/waitlists/offer-state"


@pytest.fixture
def offered_api(api):
    client = api["client"]
    assert client.post(SELECT, json=api["select"], headers=HEADERS).status_code == 200
    assert client.post(ACKNOWLEDGE, json=acknowledgment(api), headers=HEADERS).status_code == 200
    return api


def body(api, path):
    return {**acknowledgment(api), **({"outcome": "EXPIRED"} if path == CLOSE else {})}


@pytest.mark.parametrize("path", [CLOSE, STATE])
@pytest.mark.parametrize("authorization", [
    None, "Bearer student-token", "Service wrong-token", f"Bearer {TOKEN}",
    "Service", f"Service  {TOKEN}", f"Service {TOKEN} extra",
    "Service " + "backend-endpoint-test-" + "b" * 32,
])
def test_service_authentication_is_required(api, path, authorization):
    before = snapshot(api)
    response = api["client"].post(path, json=body(api, path), headers=(
        {} if authorization is None else {"Authorization": authorization}
    ))
    assert_error(response, 401, "INVALID_SERVICE_CREDENTIAL")
    assert response.headers["WWW-Authenticate"] == "Service"
    assert snapshot(api) == before and api["backend_requests"] == []


@pytest.mark.parametrize("path", [CLOSE, STATE])
def test_duplicate_credentials_are_rejected(api, path):
    response = api["client"].post(path, json=body(api, path), headers=[
        ("Authorization", f"Service {TOKEN}"), ("Authorization", f"Service {TOKEN}"),
    ])
    assert_error(response, 401, "INVALID_SERVICE_CREDENTIAL")


@pytest.mark.parametrize("path", [CLOSE, STATE])
@pytest.mark.parametrize("changes", [
    {"operationId": "bad-uuid"}, {"operationId": 123},
    {"entryId": 1}, {"entryId": True}, {"entryId": "01"}, {"entryId": "-1"},
    {"offerId": "0"}, {"offerId": "9223372036854775808"}, {"offerId": None},
    {"extra": "secret-input"},
])
def test_invalid_bindings_and_extra_fields_are_redacted(api, path, changes):
    before = snapshot(api)
    response = api["client"].post(path, json={**body(api, path), **changes}, headers=HEADERS)
    assert_error(response, 422, "VALIDATION_ERROR")
    assert "secret-input" not in response.text and snapshot(api) == before


@pytest.mark.parametrize("outcome", ["UNKNOWN", "expired", None, 1, True])
def test_unknown_outcomes_are_rejected(api, outcome):
    before = snapshot(api)
    response = api["client"].post(CLOSE, json={**body(api, CLOSE), "outcome": outcome}, headers=HEADERS)
    assert_error(response, 422, "VALIDATION_ERROR")
    assert snapshot(api) == before


def test_state_read_rejects_outcome_and_closure_requires_it(api):
    for path, payload in [(STATE, body(api, CLOSE)), (CLOSE, body(api, STATE))]:
        assert_error(api["client"].post(path, json=payload, headers=HEADERS), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("outcome,status", [
    ("DECLINED", "CANCELLED"), ("LEFT", "CANCELLED"),
    ("EXPIRED", "OFFER_EXPIRED"), ("INVALIDATED", "OFFER_EXPIRED"),
])
def test_routes_echo_exact_contract_and_preserve_history_on_replay(offered_api, outcome, status):
    api = offered_api
    payload = {**acknowledgment(api), "outcome": outcome}
    history = snapshot(api)[1]
    initial = api["client"].post(STATE, json=acknowledgment(api), headers=HEADERS)
    assert initial.json() == {**acknowledgment(api), "status": "OFFERED"}
    first = api["client"].post(CLOSE, json=payload, headers=HEADERS)
    assert first.status_code == 200 and first.json() == {**payload, "status": status}
    assert first.headers["Cache-Control"] == "no-store"
    after = snapshot(api)
    assert after[1] == history
    assert api["client"].post(CLOSE, json=payload, headers=HEADERS).json() == first.json()
    assert api["client"].post(STATE, json=acknowledgment(api), headers=HEADERS).json() == {
        **acknowledgment(api), "status": status,
    }
    assert snapshot(api) == after and api["backend_requests"] == []


@pytest.mark.parametrize("path", [CLOSE, STATE])
@pytest.mark.parametrize("changes", [
    {"operationId": str(uuid4())}, {"entryId": "999"}, {"offerId": "74"},
])
def test_mismatched_binding_returns_domain_conflict(offered_api, path, changes):
    api = offered_api
    before = snapshot(api)
    response = api["client"].post(path, json={**body(api, path), **changes}, headers=HEADERS)
    assert_error(response, 409, "OPERATION_CONFLICT")
    assert snapshot(api) == before


@pytest.mark.parametrize("path", [CLOSE, STATE])
def test_storage_lock_timeout_is_retryable_without_mutation(offered_api, path):
    api = offered_api
    before = snapshot(api)
    with Session(api["database"]) as holder:
        get_entry_for_update(holder, 1)
        response = api["client"].post(path, json=body(api, path), headers=HEADERS)
    assert_error(response, 503, "WAITLIST_STORAGE_UNAVAILABLE")
    assert response.json()["detail"]["retryable"] and response.headers["Retry-After"] == "5"
    assert snapshot(api) == before


def test_failed_database_update_rolls_back_and_returns_retryable_error(offered_api):
    api = offered_api
    before = snapshot(api)

    def fail_update(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("UPDATE waitlist_entries"):
            raise OperationalError("private query", {}, Exception("private storage data"))

    event.listen(api["database"], "before_cursor_execute", fail_update)
    try:
        response = api["client"].post(CLOSE, json=body(api, CLOSE), headers=HEADERS)
    finally:
        event.remove(api["database"], "before_cursor_execute", fail_update)
    assert_error(response, 503, "WAITLIST_STORAGE_UNAVAILABLE")
    assert "private" not in response.text and snapshot(api) == before


def test_claimed_entry_read_is_current_and_closure_is_rejected(offered_api):
    api = offered_api
    assert api["client"].post("/api/v1/internal/waitlists/claim", json=acknowledgment(api),
                              headers=HEADERS).status_code == 200
    before = snapshot(api)
    response = api["client"].post(STATE, json=acknowledgment(api), headers=HEADERS)
    assert response.json() == {**acknowledgment(api), "status": "CLAIMED"}
    assert_error(api["client"].post(CLOSE, json=body(api, CLOSE), headers=HEADERS),
                 409, "WAITLIST_ENTRY_NOT_ACTIVE")
    assert snapshot(api) == before
