"""Exercise legacy catalog filtering through the actual availability HTTP client."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl, ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.db import get_db
from app.models import Resource
from app.modules.auth.security import create_access_token
from app.modules.resources.availability_client import get_reservation_client
from app.modules.resources.router import router
from app.modules.users.models import User


PATH = "/api/v1/resources/availability"
START = (datetime.now(UTC) + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
END = START + timedelta(hours=1)


def room(resource_id, **changes):
    values = {
        "id": resource_id, "name": f"Room {resource_id:04}", "kind": "ROOM",
        "category": "study_room", "capacity": 4, "features": ["whiteboard", "projector"],
        "location": "Library", "status": "ACTIVE",
    }
    return Resource(**{**values, **changes})


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "catalog-availability-test-only-secret-32-bytes")
    monkeypatch.setattr(settings, "catalog_availability_source", "reservation_service")
    monkeypatch.setattr(settings, "reservation_api_url", AnyHttpUrl("http://reservation:8000"))
    state = SimpleNamespace(
        db=Mock(spec=Session), user=User(id=7, role="student", status="ACTIVE"),
        resources=[
            room(1), room(2),
            room(3, category="camera", kind="EQUIPMENT", capacity=None, features=["tripod"]),
            room(4, capacity=6, features=["whiteboard"]),
            room(5, capacity=6, status="MAINTENANCE"),
        ],
        blocked={1}, local_blocked={2}, requests=[], clients=[],
    )
    state.headers = {"Authorization": f"Bearer {create_access_token(7)}"}
    state.db.get.return_value = state.user
    state.db.scalars.return_value.all.side_effect = lambda: state.resources
    state.db.execute.return_value.scalars.side_effect = lambda: iter(state.local_blocked)

    def success(request, payload):
        return httpx.Response(200, json={
            "startTime": payload["startTime"], "endTime": payload["endTime"],
            "items": [
                {"resourceId": str(resource_id), "isAvailable": resource_id not in state.blocked}
                for resource_id in payload["resourceIds"]
            ],
        })

    state.success = success
    state.respond = success

    def handler(request):
        assert str(request.url) == "http://reservation:8000/api/v1/reservations/availability"
        assert request.headers["Authorization"] == state.headers["Authorization"]
        state.requests.append(request)
        return state.respond(request, json.loads(request.content))

    def reservation_client():
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            state.clients.append(client)
            yield client

    app = FastAPI()
    app.include_router(router)
    # Keep real backend authentication, catalog loading, and the batch client.
    app.dependency_overrides = {
        get_db: lambda: state.db,
        get_reservation_client: reservation_client,
    }
    with TestClient(app) as client:
        state.client = client
        yield state


def search(api, **params):
    return api.client.get(PATH, headers=api.headers, params={
        "startTime": START.isoformat(), "endTime": END.isoformat(), **params,
    })


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_combined_filters_are_applied_before_the_service_call_and_contract_is_preserved(api, role):
    api.user.role = role
    response = search(api, category="study_room", minCapacity=4,
                      features="whiteboard,projector,whiteboard", availableOnly="false")

    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert [(item["id"], item["isAvailable"]) for item in body["items"]] == [
        ("2", True), ("1", False),
    ]
    assert all(item["status"] == "active" and item["nextAvailableTime"] is None
               for item in body["items"])
    assert body["filters"] == {
        "category": "study_room", "minCapacity": 4, "features": ["whiteboard", "projector"],
        "startTime": START.isoformat(), "endTime": END.isoformat(), "availableOnly": False,
    }
    assert body["pagination"] == {"page": 1, "pageSize": 20, "totalItems": 2, "totalPages": 1}
    assert len(api.requests) == 1
    assert json.loads(api.requests[0].content)["resourceIds"] == [1, 2]
    assert all(client.is_closed for client in api.clients)
    api.db.execute.assert_not_called()  # Local allocation rows disagree with the service.
    api.db.commit.assert_not_called()


def test_available_filtering_fills_the_page_from_later_candidates(api):
    api.resources = [room(resource_id) for resource_id in range(1, 5)]
    api.blocked = {1, 2}
    first = search(api, pageSize=2)
    past_last = search(api, page=2, pageSize=2)

    assert first.status_code == past_last.status_code == 200
    assert [item["id"] for item in first.json()["items"]] == ["3", "4"]
    assert first.json()["filters"]["availableOnly"] is True
    assert first.json()["pagination"] == {
        "page": 1, "pageSize": 2, "totalItems": 2, "totalPages": 1,
    }
    assert past_last.json()["items"] == []
    assert past_last.json()["pagination"] == {
        "page": 2, "pageSize": 2, "totalItems": 2, "totalPages": 1,
    }
    assert all(json.loads(request.content)["resourceIds"] == [1, 2, 3, 4]
               for request in api.requests)


def test_filtering_and_totals_span_service_batch_boundaries(api):
    api.resources = [room(resource_id) for resource_id in range(1, 504)]
    api.blocked = set(range(1, 501))
    response = search(api, pageSize=2)

    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["items"]] == ["501", "502"]
    assert response.json()["pagination"] == {
        "page": 1, "pageSize": 2, "totalItems": 3, "totalPages": 2,
    }
    assert [len(json.loads(request.content)["resourceIds"]) for request in api.requests] == [500, 3]
    assert len(api.clients) == 1
    assert api.clients[0].is_closed
    api.db.execute.assert_not_called()


@pytest.mark.parametrize("empty_catalog", [False, True])
def test_empty_candidates_skip_the_service_and_return_zero_totals(api, empty_catalog):
    if empty_catalog:
        api.resources = []
        response = search(api)
    else:
        response = search(api, category="camera", minCapacity=1)

    assert response.status_code == 200, response.text
    assert response.json()["items"] == []
    assert response.json()["pagination"]["totalItems"] == 0
    assert response.json()["pagination"]["totalPages"] == 0
    assert api.requests == []
    api.db.execute.assert_not_called()


def test_browsing_without_time_does_not_request_availability(api):
    response = api.client.get(PATH, headers=api.headers, params={"availableOnly": "true"})

    assert response.status_code == 200, response.text
    assert response.json()["filters"]["availableOnly"] is None
    assert all(item["isAvailable"] is None for item in response.json()["items"])
    assert api.requests == []
    api.db.execute.assert_not_called()


@pytest.mark.parametrize("params", [
    {"category": "unknown"}, {"features": "unknown"}, {"minCapacity": 0}, {"page": 0},
    {"endTime": ""}, {"endTime": START.isoformat()},
    {"startTime": START.replace(tzinfo=None).isoformat()},
    {"endTime": (START + timedelta(minutes=5)).isoformat()},
])
def test_invalid_filters_preserve_422_and_skip_the_service(api, params):
    response = search(api, **params)

    assert response.status_code == 422, response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert "detail" in response.json()
    assert api.requests == []
    api.db.execute.assert_not_called()


@pytest.mark.parametrize("authorization", [None, "Bearer invalid"])
def test_authentication_failures_stop_before_catalog_and_service_reads(api, authorization):
    response = api.client.get(PATH, headers={} if authorization is None else {
        "Authorization": authorization,
    })

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Cache-Control"] == "no-store"
    assert api.requests == []
    api.db.scalars.assert_not_called()
    api.db.get.assert_not_called()


def test_suspended_account_does_not_reach_availability(api):
    api.user.status = "SUSPENDED"
    assert search(api).status_code == 401
    assert api.requests == []
    api.db.scalars.assert_not_called()


@pytest.mark.parametrize("available_only", ["true", "false"])
@pytest.mark.parametrize("failure", ["unavailable", "incomplete", "timeout", "unauthorized"])
def test_service_failures_never_fall_back_to_local_allocations(api, available_only, failure):
    def respond(request, payload):
        if failure == "timeout":
            raise httpx.ReadTimeout("unavailable", request=request)
        if failure == "incomplete":
            body = json.loads(api.success(request, payload).content)
            body["items"] = body["items"][:-1]
            return httpx.Response(200, json=body)
        return httpx.Response(401 if failure == "unauthorized" else 503)

    api.respond = respond
    response = search(api, availableOnly=available_only)

    assert response.status_code == (401 if failure == "unauthorized" else 503), response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert "items" not in response.json()
    if failure != "unauthorized":
        assert response.json()["detail"]["code"] == "AVAILABILITY_CHECK_UNAVAILABLE"
        assert response.json()["detail"]["retryable"] is True
        assert response.headers["Retry-After"] == "5"
    assert all(client.is_closed for client in api.clients)
    api.db.execute.assert_not_called()


def test_failed_second_batch_returns_no_partial_catalog_page(api):
    api.resources = [room(resource_id) for resource_id in range(1, 1002)]

    def respond(request, payload):
        return api.success(request, payload) if len(api.requests) == 1 else httpx.Response(503)

    api.respond = respond
    response = search(api)

    assert response.status_code == 503
    assert len(api.requests) == 2
    assert "items" not in response.json()
    api.db.execute.assert_not_called()


def test_explicit_backend_source_preserves_existing_data_without_service_calls(api, monkeypatch):
    monkeypatch.setattr(settings, "catalog_availability_source", "backend")
    response = search(api, category="study_room", availableOnly="false")

    assert response.status_code == 200, response.text
    assert {item["id"]: item["isAvailable"] for item in response.json()["items"]} == {
        "1": True, "2": False, "4": True,
    }
    assert api.requests == []
    api.db.execute.assert_called_once()


def test_source_switch_defaults_to_backend_and_accepts_only_known_sources(monkeypatch):
    monkeypatch.delenv("CATALOG_AVAILABILITY_SOURCE", raising=False)
    assert Settings(_env_file=None).catalog_availability_source == "backend"
    monkeypatch.setenv("CATALOG_AVAILABILITY_SOURCE", "reservation_service")
    assert Settings(_env_file=None).catalog_availability_source == "reservation_service"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, catalog_availability_source="unknown")
