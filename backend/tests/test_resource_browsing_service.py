"""Resource browsing with real PostgreSQL filters and simulated availability HTTP."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import settings
from app.core.db import get_db
from app.models import Resource
from app.models.allocation import ResourceAllocation
from app.models.reservation import Reservation
from app.modules.auth.security import create_access_token
from app.modules.resources.availability_client import get_reservation_client
from app.modules.users.models import User
from test_resource_migration import catalog_db  # noqa: F401


START = (datetime.now(UTC) + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
END = START + timedelta(hours=1)


def room(**changes):
    return Resource(**{
        "name": "Same room", "kind": "ROOM", "category": "study_room", "capacity": 4,
        "features": ["whiteboard", "projector"], "location": "Library", **changes,
    })


def camera(**changes):
    return Resource(**{
        "name": "Camera", "kind": "EQUIPMENT", "category": "camera", "equipment_type": "camera",
        "capacity": None, "features": ["tripod", "sd_card"], "location": "Desk", **changes,
    })


@pytest.fixture
def api(catalog_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "jwt_secret", "resource-browsing-service-test-secret-32-bytes")
    monkeypatch.setattr(settings, "catalog_availability_source", "reservation_service")
    monkeypatch.setattr(settings, "reservation_api_url", AnyHttpUrl("http://reservation:8000"))
    with Session(catalog_db) as db:
        resources = [
            room(), room(), camera(), camera(),
            camera(name="Laptop", category="laptop", equipment_type="laptop", features=["webcam"]),
            camera(status="MAINTENANCE"), room(capacity=6, features=["whiteboard"]),
            camera(name="Basic camera", features=["tripod"]),
        ]
        user = User(email=f"browse-{uuid4().hex}@example.com", password_hash="test", name="Student")
        db.add_all([*resources, user])
        db.flush()
        # The old database blocks the other camera: service mode must ignore this claim.
        reservation = Reservation(
            user_id=user.id, resource_id=resources[3].id, start_time=START, end_time=END,
        )
        db.add(reservation)
        db.flush()
        db.add(ResourceAllocation(
            resource_id=resources[3].id, reservation_id=reservation.id,
            start_time=START, end_time=END,
        ))
        db.flush()
        state = SimpleNamespace(
            db=db, resources=resources, user=user, blocked={resources[2].id},
            requests=[], clients=[], statements=[],
        )
        state.headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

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

        def record_statement(connection, cursor, statement, parameters, context, executemany):
            state.statements.append(statement)

        app = FastAPI()
        app.include_router(api_router)
        app.dependency_overrides = {
            get_db: lambda: db,
            get_reservation_client: reservation_client,
        }
        event.listen(catalog_db, "before_cursor_execute", record_statement)
        try:
            with TestClient(app) as client:
                state.client = client
                yield state
        finally:
            event.remove(catalog_db, "before_cursor_execute", record_statement)
            db.rollback()


def search(api, **changes):
    return api.client.get("/api/v1/resources", headers=api.headers, params={
        "startTime": START.isoformat(), "endTime": END.isoformat(), **changes,
    })


def assert_no_local_allocations(api):
    assert all("resource_allocations" not in statement for statement in api.statements)


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_equipment_filters_response_fields_and_remote_source(api, role):
    api.user.role = role
    response = search(api, category="camera", equipmentType="camera",
                      features="tripod,sd_card,tripod", availableOnly="false")

    assert response.status_code == 200, response.text
    body = response.json()
    assert [(item["id"], item["isAvailable"]) for item in body["items"]] == [
        (str(api.resources[3].id), True), (str(api.resources[2].id), False),
    ]
    assert all(item["status"] == "ACTIVE" and item["kind"] == "EQUIPMENT"
               and item["equipmentType"] == "camera" and item["capacity"] is None
               and item["nextAvailableTime"] is None and item["createdAt"] and item["updatedAt"]
               for item in body["items"])
    assert body["filters"]["features"] == ["tripod", "sd_card"]
    assert body["pagination"] == {"page": 1, "pageSize": 20, "totalItems": 2, "totalPages": 1}
    assert json.loads(api.requests[0].content)["resourceIds"] == [
        api.resources[2].id, api.resources[3].id,
    ]
    assert len(api.clients) == 1 and api.clients[0].is_closed
    assert response.headers["Cache-Control"] == "no-store"
    assert_no_local_allocations(api)


def test_availability_filtering_and_counts_precede_pagination(api):
    response = search(api, category="camera", features="tripod,sd_card", pageSize=1)
    past_last = search(api, category="camera", features="tripod,sd_card", pageSize=1, page=2)

    assert response.status_code == past_last.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(api.resources[3].id)]
    assert response.json()["pagination"] == {
        "page": 1, "pageSize": 1, "totalItems": 1, "totalPages": 1,
    }
    assert past_last.json()["items"] == []
    assert past_last.json()["pagination"]["totalItems"] == 1
    assert all(len(json.loads(request.content)["resourceIds"]) == 2 for request in api.requests)
    assert_no_local_allocations(api)


def test_all_batches_contribute_to_filtering_and_totals(api):
    resources = [room(category="batch-test", name=f"Room {index:04}") for index in range(503)]
    api.db.add_all(resources)
    api.db.flush()
    api.blocked = {resource.id for resource in resources[:500]}
    response = search(api, category="batch-test", pageSize=2)

    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["items"]] == [
        str(resources[500].id), str(resources[501].id),
    ]
    assert response.json()["pagination"] == {
        "page": 1, "pageSize": 2, "totalItems": 3, "totalPages": 2,
    }
    assert [len(json.loads(request.content)["resourceIds"]) for request in api.requests] == [500, 3]
    assert len(api.clients) == 1 and api.clients[0].is_closed
    assert_no_local_allocations(api)


def test_numeric_id_tie_breaking_and_large_string_ids_are_preserved(api):
    ids = [9007199254740993, 10000000000000000]
    api.db.execute(text(
        "INSERT INTO resources (id, name, kind, category, capacity, location) "
        "OVERRIDING SYSTEM VALUE VALUES (:id, 'Same', 'ROOM', 'numeric-sort', 4, 'Library')"
    ), [{"id": resource_id} for resource_id in ids])
    first = search(api, category="numeric-sort", pageSize=1)
    second = search(api, category="numeric-sort", pageSize=1, page=2)

    assert first.status_code == second.status_code == 200
    assert first.json()["items"][0]["id"] == str(ids[0])
    assert second.json()["items"][0]["id"] == str(ids[1])
    assert first.json()["pagination"]["totalItems"] == 2
    assert_no_local_allocations(api)


def test_resource_activated_after_lookup_is_not_assumed_available(api):
    def respond(request, payload):
        api.resources[5].status = "ACTIVE"
        api.db.flush()
        return api.success(request, payload)

    api.respond = respond
    response = search(api, category="camera", features="tripod,sd_card", availableOnly="false")

    assert response.status_code == 200, response.text
    assert response.json()["pagination"]["totalItems"] == 2
    assert str(api.resources[5].id) not in [item["id"] for item in response.json()["items"]]
    assert_no_local_allocations(api)


@pytest.mark.parametrize("params", [{"equipmentType": "unknown"},
                                    {"equipmentType": "camera", "minCapacity": 1}])
def test_empty_candidates_skip_service_and_return_zero_totals(api, params):
    response = search(api, **params)

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["pagination"]["totalItems"] == 0
    assert response.json()["pagination"]["totalPages"] == 0
    assert api.requests == []
    assert_no_local_allocations(api)


def test_browsing_without_time_and_resource_detail_skip_availability(api):
    listing = api.client.get("/api/v1/resources", headers=api.headers,
                             params={"availableOnly": "true"})
    detail = api.client.get(f"/api/v1/resources/{api.resources[5].id}", headers=api.headers)

    assert listing.status_code == detail.status_code == 200
    assert listing.json()["filters"]["availableOnly"] is None
    assert all(item["isAvailable"] is None for item in listing.json()["items"])
    assert detail.json()["status"] == "MAINTENANCE"
    assert api.requests == []
    assert_no_local_allocations(api)


@pytest.mark.parametrize("params", [{"equipmentType": " "}, {"features": "unknown"},
                                    {"minCapacity": 0}, {"page": 0}, {"endTime": START.isoformat()}])
def test_invalid_filters_fail_before_service_requests(api, params):
    response = search(api, **params)

    assert response.status_code == 422
    assert response.headers["Cache-Control"] == "no-store"
    assert api.requests == []


@pytest.mark.parametrize("available_only", ["true", "false"])
@pytest.mark.parametrize("failure", ["unavailable", "incomplete", "timeout", "unauthorized"])
def test_service_failures_never_read_backend_allocations(api, available_only, failure):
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
        assert response.json()["detail"]["retryable"] is True
        assert response.headers["Retry-After"] == "5"
    assert all(client.is_closed for client in api.clients)
    assert_no_local_allocations(api)


def test_later_batch_failure_returns_no_partial_page(api):
    api.db.add_all(room(category="batch-failure") for _ in range(501))
    api.db.flush()

    def respond(request, payload):
        return api.success(request, payload) if len(api.requests) == 1 else httpx.Response(503)

    api.respond = respond
    response = search(api, category="batch-failure")

    assert response.status_code == 503
    assert len(api.requests) == 2
    assert "items" not in response.json()
    assert_no_local_allocations(api)


def test_both_catalog_paths_agree_on_service_availability(api):
    params = {"category": "camera", "features": "tripod,sd_card", "availableOnly": "false"}
    listing = search(api, **params)
    legacy = api.client.get("/api/v1/resources/availability", headers=api.headers, params={
        "startTime": START.isoformat(), "endTime": END.isoformat(), **params,
    })

    assert listing.status_code == legacy.status_code == 200
    assert {item["id"]: item["isAvailable"] for item in listing.json()["items"]} == {
        item["id"]: item["isAvailable"] for item in legacy.json()["items"]
    }
    assert_no_local_allocations(api)


def test_explicit_backend_source_uses_legacy_allocations(api, monkeypatch):
    monkeypatch.setattr(settings, "catalog_availability_source", "backend")
    response = search(api, category="camera", features="tripod,sd_card", availableOnly="false")

    assert response.status_code == 200
    assert {item["id"]: item["isAvailable"] for item in response.json()["items"]} == {
        str(api.resources[2].id): True, str(api.resources[3].id): False,
    }
    assert api.requests == []
    assert any("resource_allocations" in statement for statement in api.statements)
