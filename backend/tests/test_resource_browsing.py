"""SCRUM-58 API contracts and isolated PostgreSQL integration checks."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import settings
from app.core.db import get_db
from app.models import Resource
from app.models.allocation import ResourceAllocation
from app.models.reservation import Reservation
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.security import create_access_token
from app.modules.resources import browse_repository
from app.modules.users.models import User
from test_resource_migration import catalog_db  # noqa: F401


def room(**changes):
    values = dict(id=9007199254740993, name="Study room", kind="ROOM", category="group-study",
                  capacity=4, location="Library", features=["whiteboard"], status="ACTIVE",
                  created_at=datetime.now(UTC), updated_at=datetime.now(UTC))
    values.update(changes)
    return Resource(**values)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-resource-browsing-secret-32-bytes")
    db = Mock(spec=Session)
    user = User(id=7, role="student", status="ACTIVE")
    resource = room()
    db.get.side_effect = lambda model, _id: user if model is User else resource
    page = Mock(return_value=([(resource, None)], 1))
    monkeypatch.setattr(browse_repository, "resource_page", page)
    monkeypatch.setattr(browse_repository, "category_values", lambda _: frozenset({"group-study"}))
    monkeypatch.setattr(browse_repository, "feature_values", lambda _: frozenset({"whiteboard"}))
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db, user, resource, page, {
            "Authorization": f"Bearer {create_access_token(7)}",
        }


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_list_and_detail_contract(api, role):
    client, db, user, resource, _, headers = api
    user.role = role
    listing = client.get("/api/v1/resources", headers=headers)
    detail = client.get(f"/api/v1/resources/{resource.id}", headers=headers)
    assert listing.status_code == detail.status_code == 200
    for response in (listing, detail):
        assert response.headers["cache-control"] == "no-store"
    item = listing.json()["items"][0]
    assert item["id"] == "9007199254740993"
    assert item["kind"] == "ROOM" and item["status"] == "ACTIVE"
    assert item["isAvailable"] is None and item["nextAvailableTime"] is None
    assert detail.json() == {key: value for key, value in item.items()
                             if key not in {"isAvailable", "nextAvailableTime"}}
    assert listing.json()["pagination"] == {
        "page": 1, "pageSize": 20, "totalItems": 1, "totalPages": 1,
    }
    db.commit.assert_not_called()


@pytest.mark.parametrize("path", ["", "/1"])
@pytest.mark.parametrize("authorization", [None, "Bearer invalid"])
def test_catalog_requires_authentication(api, path, authorization):
    client, db, _, _, page, _ = api
    headers = {} if authorization is None else {"Authorization": authorization}
    response = client.get(f"/api/v1/resources{path}", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    page.assert_not_called()
    db.get.assert_not_called()


def test_suspended_user_cannot_browse(api):
    client, _, user, _, page, headers = api
    user.status = "SUSPENDED"
    assert client.get("/api/v1/resources", headers=headers).status_code == 401
    page.assert_not_called()


@pytest.mark.parametrize("resource_id", ["0", "-1", "abc", "9223372036854775808"])
def test_invalid_detail_id(api, resource_id):
    client, _, _, _, _, headers = api
    assert client.get(f"/api/v1/resources/{resource_id}", headers=headers).status_code == 422


def test_missing_detail_and_inactive_detail(api):
    client, db, user, resource, _, headers = api
    resource.status = "MAINTENANCE"
    assert client.get("/api/v1/resources/1", headers=headers).json()["status"] == "MAINTENANCE"
    db.get.side_effect = lambda model, _id: user if model is User else None
    response = client.get("/api/v1/resources/1", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize("params", [
    {"page": 0}, {"pageSize": 101}, {"pageSize": 0}, {"minCapacity": 0},
    {"category": ""}, {"category": "missing"}, {"features": "whiteboard,"},
    {"features": "missing"}, {"equipmentType": " "}, {"equipmentType": "\x00"},
    {"equipmentType": "x" * 41}, {"page": 9223372036854775808},
    {"startTime": "2030-01-01T10:00:00Z"},
    {"startTime": "2030-01-01T10:00:00", "endTime": "2030-01-01T11:00:00"},
])
def test_list_rejects_invalid_filters(api, params):
    client, _, _, _, page, headers = api
    assert client.get("/api/v1/resources", params=params, headers=headers).status_code == 422
    page.assert_not_called()


def test_normalized_filters_and_out_of_range_page(api):
    client, _, _, _, page, headers = api
    page.return_value = ([], 21)
    response = client.get("/api/v1/resources", headers=headers, params={
        "features": "whiteboard, whiteboard", "page": 9, "pageSize": 10,
        "availableOnly": "true",
    })
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["filters"]["features"] == ["whiteboard"]
    assert response.json()["filters"]["availableOnly"] is None
    assert response.json()["pagination"]["totalPages"] == 3


@pytest.fixture
def database_api(catalog_db):  # noqa: F811 - reuse the existing PostgreSQL fixture
    with Session(catalog_db) as db:
        resources = [
            room(id=None, name="Alpha", capacity=4, features=["whiteboard", "projector"]),
            room(id=None, name="Beta", capacity=6, features=["whiteboard"]),
            room(id=None, name="Alpha", capacity=4, features=["whiteboard", "projector"]),
            room(id=None, name="Camera", kind="EQUIPMENT", category="cameras", capacity=None,
                 equipment_type="camera", features=["tripod"]),
            room(id=None, name="Maintenance", status="MAINTENANCE"),
        ]
        db.add_all(resources)
        db.flush()
        start = (datetime.now(UTC) + timedelta(days=1)).replace(
            hour=12, minute=0, second=0, microsecond=0,
        )
        user = User(email="catalog-test@example.com", password_hash="test", name="Test")
        db.add(user)
        db.flush()
        reservation = Reservation(user_id=user.id, resource_id=resources[0].id,
                                  start_time=start, end_time=start + timedelta(hours=1))
        db.add(reservation)
        db.flush()
        allocation = ResourceAllocation(resource_id=resources[0].id,
                                        reservation_id=reservation.id,
                                        start_time=start, end_time=start + timedelta(hours=1))
        db.add(allocation)
        db.flush()
        app = FastAPI()
        app.include_router(api_router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: user
        with TestClient(app) as client:
            yield client, resources, start, allocation, db
        db.rollback()


def test_postgres_filters_and_stable_pagination(database_api):
    client, resources, _, _, _ = database_api
    first = client.get("/api/v1/resources", params={"category": "group-study", "pageSize": 1})
    assert first.status_code == 200
    assert first.json()["pagination"]["totalItems"] == 3
    assert first.json()["items"][0]["id"] == str(resources[0].id)
    second = client.get("/api/v1/resources", params={
        "category": "group-study", "pageSize": 1, "page": 2,
    })
    assert second.json()["items"][0]["id"] == str(resources[2].id)
    combined = client.get("/api/v1/resources", params={
        "category": "group-study", "minCapacity": 4, "features": "whiteboard,projector",
    }).json()
    assert [item["id"] for item in combined["items"]] == [
        str(resources[0].id), str(resources[2].id),
    ]
    equipment = client.get("/api/v1/resources", params={"equipmentType": "camera"}).json()
    assert len(equipment["items"]) == 1 and equipment["items"][0]["capacity"] is None
    assert client.get("/api/v1/resources", params={
        "equipmentType": "camera", "minCapacity": 1,
    }).json()["items"] == []
    assert client.get("/api/v1/resources", params={"page": 999}).json()["items"] == []
    assert client.get(f"/api/v1/resources/{resources[4].id}").json()["status"] == "MAINTENANCE"


def test_postgres_availability_matches_existing_endpoint(database_api):
    client, resources, start, allocation, db = database_api
    params = {"startTime": start.isoformat(),
              "endTime": (start + timedelta(hours=1)).isoformat(), "availableOnly": "false"}
    listing = client.get("/api/v1/resources", params=params).json()
    existing = client.get("/api/v1/resources/availability", params=params).json()
    assert {item["id"]: item["isAvailable"] for item in listing["items"]} == {
        item["id"]: item["isAvailable"] for item in existing["items"]
    }
    assert listing["items"][-1]["id"] == str(resources[0].id)
    available = client.get("/api/v1/resources", params={**params, "availableOnly": "true"})
    assert available.json()["pagination"]["totalItems"] == 3
    adjacent = client.get("/api/v1/resources", params={
        "startTime": (start + timedelta(hours=1)).isoformat(),
        "endTime": (start + timedelta(hours=2)).isoformat(),
    })
    assert adjacent.json()["pagination"]["totalItems"] == 4
    allocation.released_at = datetime.now(UTC)
    db.flush()
    assert client.get("/api/v1/resources", params={
        **params, "availableOnly": "true",
    }).json()["pagination"]["totalItems"] == 4
