"""Reservation availability client: batching, completeness, and failure behavior."""

import json
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.resources.availability_client import (
    fetch_unavailable_resource_ids, get_reservation_client,
)


START = datetime(2030, 1, 6, 19, tzinfo=UTC)
END = START + timedelta(hours=1)
MAX_ID = 9223372036854775807


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.delenv("RESERVATION_API_URL", raising=False)
    monkeypatch.delenv("RESERVATION_TIMEOUT_SECONDS", raising=False)
    return Settings(
        _env_file=None, reservation_api_url="http://reservation:8000",
        reservation_timeout_seconds=3,
    )


def response_body(ids=(101, 102)):
    return {
        "startTime": START.isoformat(), "endTime": END.isoformat(),
        "items": [
            {"resourceId": str(resource_id), "isAvailable": resource_id % 2 == 0}
            for resource_id in ids
        ],
    }


def fetch(settings, handler, ids=(101, 102), *, start=START, end=END):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return fetch_unavailable_resource_ids(
            ids, start_time=start, end_time=end, token="existing-token",
            client=client, settings=settings,
        )


def assert_unavailable(error):
    assert error.status_code == 503
    assert error.detail == {
        "code": "AVAILABILITY_CHECK_UNAVAILABLE",
        "message": "Availability could not be checked. Please try again.",
        "fieldErrors": [], "retryable": True,
    }
    assert error.headers == {"Retry-After": "5", "Cache-Control": "no-store"}


def test_client_posts_correct_endpoint_token_window_and_timeout(settings):
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "POST"
        assert str(request.url) == "http://reservation:8000/api/v1/reservations/availability"
        assert request.headers["Authorization"] == "Bearer existing-token"
        assert request.headers["Content-Type"] == "application/json"
        assert request.extensions["timeout"] == dict.fromkeys(("connect", "read", "write", "pool"), 3)
        assert json.loads(request.content) == {
            "resourceIds": [101, 102], "startTime": START.isoformat(), "endTime": END.isoformat(),
        }
        return httpx.Response(200, json=response_body())

    offset = timezone(timedelta(hours=-5))
    assert fetch(settings, handler, start=START.astimezone(offset), end=END.astimezone(offset)) == {101}
    assert len(requests) == 1


@pytest.mark.parametrize("size,expected_batches", [(1, [1]), (500, [500]), (501, [500, 1]),
                                                   (1001, [500, 500, 1])])
def test_large_catalogs_are_batched_and_results_combined(settings, size, expected_batches):
    batches = []

    def handler(request):
        ids = json.loads(request.content)["resourceIds"]
        batches.append(ids)
        return httpx.Response(200, json=response_body(ids))

    ids = list(range(1, size + 1))
    assert fetch(settings, handler, ids) == frozenset(range(1, size + 1, 2))
    assert [len(batch) for batch in batches] == expected_batches
    assert [resource_id for batch in batches for resource_id in batch] == ids


def test_duplicate_candidates_are_sent_once_in_first_occurrence_order(settings):
    def handler(request):
        assert json.loads(request.content)["resourceIds"] == [102, 101]
        body = response_body([101, 102])  # Match IDs, not response order.
        body["extra"] = "future field"
        body["items"][0]["extra"] = "future field"
        return httpx.Response(200, json=body)

    assert fetch(settings, handler, [102, 101, 102]) == {101}


def test_empty_candidates_do_not_make_a_request(settings):
    def handler(request):
        pytest.fail("Empty candidates must not call the service")

    assert fetch(settings, handler, []) == frozenset()


def test_large_bigint_ids_remain_exact(settings):
    assert fetch(settings, lambda _: httpx.Response(200, json=response_body([MAX_ID])), [MAX_ID]) == {
        MAX_ID,
    }


def test_equivalent_response_offsets_are_accepted(settings):
    body = response_body()
    body["startTime"] = "2030-01-06T14:00:00-05:00"
    body["endTime"] = "2030-01-06T15:00:00-05:00"
    assert fetch(settings, lambda _: httpx.Response(200, json=body)) == {101}


@pytest.mark.parametrize("items", [
    [], [{"resourceId": "101", "isAvailable": False}],
    [{"resourceId": "101", "isAvailable": False}] * 2,
    [{"resourceId": "101", "isAvailable": False}, {"resourceId": "999", "isAvailable": True}],
    None, {}, "not a list",
])
def test_missing_duplicate_or_unexpected_results_are_unavailable(settings, items):
    body = {**response_body(), "items": items}
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(200, json=body))
    assert_unavailable(error.value)


@pytest.mark.parametrize("resource_id", [101, True, None, "0", "-1", "0101", "+101", "101\n",
                                         " 101", "101.0", "１０１", str(MAX_ID + 1), "1" * 20])
def test_invalid_response_ids_are_unavailable(settings, resource_id):
    body = response_body()
    body["items"][0]["resourceId"] = resource_id
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(200, json=body))
    assert_unavailable(error.value)


@pytest.mark.parametrize("flag", [None, 0, 1, "true", "false", [], {}])
def test_response_flags_must_be_json_booleans(settings, flag):
    body = response_body()
    body["items"][0]["isAvailable"] = flag
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(200, json=body))
    assert_unavailable(error.value)


@pytest.mark.parametrize("field", ["startTime", "endTime"])
@pytest.mark.parametrize("value", [None, 1893956400, "1893956400", "invalid", "2030-01-06T19:00:00",
                                   "2030-01-06T21:00:00Z", "0001-01-01T00:00:00+01:00"])
def test_invalid_or_mismatched_response_windows_are_unavailable(settings, field, value):
    body = {**response_body(), field: value}
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(200, json=body))
    assert_unavailable(error.value)


@pytest.mark.parametrize("body", [None, [], {}, {"items": []}, {"startTime": "2030-01-06T19:00:00Z"}])
def test_invalid_response_objects_are_unavailable(settings, body):
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(200, json=body))
    assert_unavailable(error.value)


def test_non_json_success_is_unavailable(settings):
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(200, content="private upstream text"))
    assert_unavailable(error.value)


@pytest.mark.parametrize("status", [204, 301, 302, 307, 403, 404, 422, 429, 500, 503])
def test_unexpected_http_statuses_fail_without_redirects_or_retries(settings, status):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, headers={"Location": "http://other.invalid/collect-token"})

    with pytest.raises(HTTPException) as error:
        fetch(settings, handler)
    assert_unavailable(error.value)
    assert len(requests) == 1


def test_401_requires_sign_in_without_forwarding_upstream_body(settings):
    with pytest.raises(HTTPException) as error:
        fetch(settings, lambda _: httpx.Response(401, content="private upstream text"))
    assert error.value.status_code == 401
    assert error.value.detail["code"] == "INVALID_TOKEN"
    assert error.value.headers == {"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"}


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadTimeout, httpx.PoolTimeout,
                                     httpx.RemoteProtocolError])
def test_transport_failures_are_unavailable_without_retrying(settings, failure):
    requests = []

    def handler(request):
        requests.append(request)
        raise failure("private connection details", request=request)

    with pytest.raises(HTTPException) as error:
        fetch(settings, handler)
    assert_unavailable(error.value)
    assert len(requests) == 1


@pytest.mark.parametrize("failure", ["incomplete", "unavailable", "unauthorized", "timeout"])
def test_later_batch_failure_discards_results_and_stops_further_batches(settings, failure):
    requests = []

    def handler(request):
        requests.append(request)
        ids = json.loads(request.content)["resourceIds"]
        if len(requests) == 1:
            return httpx.Response(200, json=response_body(ids))
        if failure == "timeout":
            raise httpx.ReadTimeout("private connection details", request=request)
        if failure == "incomplete":
            return httpx.Response(200, json=response_body(ids[:-1]))
        return httpx.Response(401 if failure == "unauthorized" else 503)

    with pytest.raises(HTTPException) as error:
        fetch(settings, handler, list(range(1, 1002)))
    if failure == "unauthorized":
        assert error.value.status_code == 401
    else:
        assert_unavailable(error.value)
    assert len(requests) == 2


@pytest.mark.parametrize("raises", [False, True])
def test_request_scoped_http_client_closes_on_success_or_failure(settings, raises):
    provider = get_reservation_client(settings)
    client = next(provider)
    assert not client.is_closed
    assert client.timeout.read == 3
    assert client.follow_redirects is False
    if raises:
        with pytest.raises(RuntimeError):
            provider.throw(RuntimeError("request failed"))
    else:
        provider.close()
    assert client.is_closed


def test_reservation_configuration_defaults_and_environment(monkeypatch):
    monkeypatch.delenv("RESERVATION_API_URL", raising=False)
    monkeypatch.delenv("RESERVATION_TIMEOUT_SECONDS", raising=False)
    defaults = Settings(_env_file=None)
    assert str(defaults.reservation_api_url) == "http://localhost:8002/"
    assert defaults.reservation_timeout_seconds == 2
    monkeypatch.setenv("RESERVATION_API_URL", "https://reservation.example.test")
    monkeypatch.setenv("RESERVATION_TIMEOUT_SECONDS", "5")
    configured = Settings(_env_file=None)
    assert str(configured.reservation_api_url) == "https://reservation.example.test/"
    assert configured.reservation_timeout_seconds == 5


@pytest.mark.parametrize("value", ["invalid", "ftp://reservation", "http://reservation/api/v1",
                                   "http://reservation/?query=1", "http://reservation/#fragment",
                                   "http://user:password@reservation"])
def test_invalid_reservation_origins_are_rejected(settings, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, reservation_api_url=value)


@pytest.mark.parametrize("value", [0, -1, 31, float("inf"), float("nan")])
def test_invalid_reservation_timeouts_are_rejected(settings, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, reservation_timeout_seconds=value)
