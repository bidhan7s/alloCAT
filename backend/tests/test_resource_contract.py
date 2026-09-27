"""SCRUM-59: seeded data, ORM enforcement, and catalog API contracts.

PostgreSQL checks reuse the migration suite's uniquely named temporary schema.
"""

from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import insert, null
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import settings
from app.core.db import get_db
from app.models import Resource
from app.modules.auth.security import create_access_token
from app.modules.users.models import User
from app.seed import seed_database
from test_resource_migration import catalog_db as _catalog_db

catalog_db = _catalog_db


ROOM = {
    "name": "Library study room", "kind": "ROOM", "category": "study",
    "location": "Library floor 2", "capacity": 6, "features": ["whiteboard", "wi-fi"],
}
EQUIPMENT = {
    "name": "Loan camera", "kind": "EQUIPMENT", "category": "cameras",
    "location": "Equipment desk", "equipment_type": "camera", "features": ["tripod"],
}


@pytest.mark.parametrize("field", ["name", "kind", "category", "location"])
@pytest.mark.parametrize("explicit_null", [False, True], ids=["omitted", "null"])
def test_orm_insert_rejects_missing_required_fields(catalog_db, field, explicit_null):
    values = dict(ROOM)
    values.pop(field)
    if explicit_null:
        values[field] = None
    with Session(catalog_db) as db:
        db.add(Resource(**values))
        with pytest.raises(IntegrityError) as error:
            db.flush()
        assert error.value.orig.sqlstate == "23502"
        assert error.value.orig.diag.column_name == field
        db.rollback()


@pytest.mark.parametrize("field", ["features", "status", "created_at", "updated_at"])
def test_orm_insert_rejects_explicit_sql_null_for_defaulted_fields(catalog_db, field):
    # Python None can mean "use the server default"; null() forces SQL NULL.
    with Session(catalog_db) as db:
        with pytest.raises(IntegrityError) as error:
            db.execute(insert(Resource).values(**{**ROOM, field: null()}))
        assert error.value.orig.sqlstate == "23502"
        assert error.value.orig.diag.column_name == field
        db.rollback()


@pytest.mark.parametrize("features", ["whiteboard", {"whiteboard": True}, 1])
def test_orm_features_reject_non_list_values(features):
    with pytest.raises(ValueError, match="Attribute 'features'"):
        Resource(**{**ROOM, "features": features})


@pytest.mark.parametrize("values, field, constraint", [
    (ROOM, "capacity", "ck_resources_capacity"),
    (EQUIPMENT, "equipment_type", "ck_resources_equipment_type"),
])
def test_orm_insert_requires_kind_specific_field(catalog_db, values, field, constraint):
    incomplete = {key: value for key, value in values.items() if key != field}
    with Session(catalog_db) as db:
        db.add(Resource(**incomplete))
        with pytest.raises(IntegrityError) as error:
            db.flush()
        assert error.value.orig.sqlstate == "23514"
        assert error.value.orig.diag.constraint_name == constraint
        db.rollback()


@pytest.fixture
def catalog_api(catalog_db, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "scrum-59-test-only-signing-secret-32-bytes")
    # An outer transaction isolates each test, including accidental API commits.
    with catalog_db.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                user = User(email="scrum59@example.com", name="Catalog reader", password_hash="test")
                db.add(user)
                db.flush()
                app = FastAPI()
                app.include_router(api_router)
                app.dependency_overrides[get_db] = lambda: db
                with TestClient(app) as client:
                    client.headers["Authorization"] = f"Bearer {create_access_token(user.id)}"
                    yield client, db
        finally:
            transaction.rollback()


def assert_resource_json(payload, resource):
    """Assert the public contract independently of the response schema classes."""
    assert set(payload) == {
        "id", "name", "kind", "category", "location", "equipmentType", "capacity",
        "features", "status", "createdAt", "updatedAt",
    }
    assert payload["id"] == str(resource.id)
    for field in ("name", "kind", "category", "location", "capacity", "features", "status"):
        assert payload[field] == getattr(resource, field)
    assert payload["equipmentType"] == resource.equipment_type
    for key, value in (("createdAt", resource.created_at), ("updatedAt", resource.updated_at)):
        timestamp = datetime.fromisoformat(payload[key].replace("Z", "+00:00"))
        assert timestamp.tzinfo is not None
        assert timestamp == value


def test_database_rows_round_trip_through_list_and_detail(catalog_api):
    client, db = catalog_api
    resources = [Resource(**ROOM), Resource(**EQUIPMENT)]
    db.add_all(resources)
    db.flush()
    by_id = {str(resource.id): resource for resource in resources}
    db.expire_all()  # Read persisted values rather than relying on constructed ORM objects.

    response = client.get("/api/v1/resources")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {"items", "filters", "pagination"}
    assert body["pagination"] == {"page": 1, "pageSize": 20, "totalItems": 2, "totalPages": 1}
    assert body["filters"] == {
        "category": None, "minCapacity": None, "features": [], "equipmentType": None,
        "startTime": None, "endTime": None, "availableOnly": None,
    }
    assert len(body["items"]) == 2
    assert {item["id"] for item in body["items"]} == set(by_id)
    for item in body["items"]:
        assert item.pop("isAvailable") is None
        assert item.pop("nextAvailableTime") is None
        assert_resource_json(item, by_id[item["id"]])
        detail = client.get(f"/api/v1/resources/{item['id']}")
        assert detail.status_code == 200
        assert detail.headers["cache-control"] == "no-store"
        assert detail.json() == item


def test_seeded_resources_are_available_through_list_and_detail(catalog_api):
    client, db = catalog_api
    result = seed_database(db, app_env="test")
    assert (result.users_created, result.resources_created, result.categories) == (22, 30, 6)

    listing = client.get("/api/v1/resources", params={"pageSize": 100})
    assert listing.status_code == 200
    body = listing.json()
    assert body["pagination"] == {
        "page": 1, "pageSize": 100, "totalItems": 12, "totalPages": 1,
    }
    assert len(body["items"]) == 12
    assert {item["category"] for item in body["items"]} == {
        "individual-study", "group-study", "meeting-rooms",
        "laptops", "projectors", "cameras",
    }
    assert all(item["status"] == "ACTIVE" for item in body["items"])

    seeded_item = body["items"][0]
    detail = client.get(f"/api/v1/resources/{seeded_item['id']}")
    assert detail.status_code == 200
    assert detail.json() == {
        key: value for key, value in seeded_item.items()
        if key not in {"isAvailable", "nextAvailableTime"}
    }


@pytest.mark.parametrize("status", ["DISABLED", "MAINTENANCE", "RETIRED"])
def test_inactive_resource_is_hidden_from_list_but_has_detail(catalog_api, status):
    client, db = catalog_api
    resource = Resource(**ROOM, status=status)
    db.add(resource)
    db.flush()
    listing = client.get("/api/v1/resources")
    assert listing.status_code == 200
    assert listing.json()["items"] == []
    assert listing.json()["pagination"]["totalItems"] == 0
    detail = client.get(f"/api/v1/resources/{resource.id}")
    assert detail.status_code == 200
    assert_resource_json(detail.json(), resource)


def test_empty_database_catalog_is_success(catalog_api):
    client, _ = catalog_api
    response = client.get("/api/v1/resources")
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["pagination"] == {
        "page": 1, "pageSize": 20, "totalItems": 0, "totalPages": 0,
    }


def test_missing_and_deleted_resource_return_not_found(catalog_api):
    client, db = catalog_api
    resource = Resource(**ROOM)
    db.add(resource)
    db.flush()
    resource_id = resource.id
    assert client.get(f"/api/v1/resources/{resource_id}").status_code == 200
    db.delete(resource)
    db.flush()
    for missing_id in (resource_id, 9223372036854775807):
        response = client.get(f"/api/v1/resources/{missing_id}")
        assert response.status_code == 404
        assert response.json() == {"detail": {
            "code": "RESOURCE_NOT_FOUND", "message": "Resource not found.", "fieldErrors": [],
        }}
