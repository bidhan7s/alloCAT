"""Exercise creation through the API and the real authentication dependencies."""

from datetime import UTC, datetime
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import settings
from app.core.db import get_db
from app.models.resource import Resource
from app.modules.auth.security import create_access_token
from app.modules.resources.creation_repository import add_resource
from app.modules.resources.creation_schemas import ResourceCreate
from app.modules.users.models import User
from test_resource_migration import catalog_db  # noqa: F401


ROOM = {"name": "Study room", "kind": "ROOM", "category": "study_room",
        "location": "Library", "capacity": 4}
EQUIPMENT = {"name": "Camera", "kind": "EQUIPMENT", "category": "camera",
             "location": "Desk", "equipmentType": "camera"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-resource-creation-secret-32-bytes")
    db = Mock(spec=Session)
    db.get.return_value = User(id=7, role="administrator", status="ACTIVE")

    def refresh(resource):
        resource.id = 9007199254740993
        resource.created_at = resource.updated_at = datetime.now(UTC)

    db.refresh.side_effect = refresh
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db, {"Authorization": f"Bearer {create_access_token(7)}"}


@pytest.mark.parametrize("body", [ROOM, EQUIPMENT])
def test_administrator_creates_resource(api, body):
    client, db, headers = api
    response = client.post("/api/v1/resources", json=body, headers=headers)
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert result["id"] == "9007199254740993"
    assert result["status"] == "ACTIVE" and result["features"] == []
    assert result["name"] == body["name"]
    assert result["equipmentType"] == body.get("equipmentType")
    assert result["capacity"] == body.get("capacity")
    assert result["createdAt"] == result["updatedAt"]
    resource = db.add.call_args.args[0]
    assert isinstance(resource, Resource)
    assert resource.kind == body["kind"]
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(resource)


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_unauthenticated_request_never_writes(api, headers):
    client, db, _ = api
    response = client.post("/api/v1/resources", json=ROOM, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    db.add.assert_not_called()
    db.commit.assert_not_called()


@pytest.mark.parametrize("role", ["student", "unknown"])
def test_database_role_controls_access_even_with_client_role(api, role):
    client, db, headers = api
    db.get.return_value.role = role
    response = client.post("/api/v1/resources", json={**ROOM, "role": "administrator"},
                           headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "FORBIDDEN"
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_suspended_administrator_never_writes(api):
    client, db, headers = api
    db.get.return_value.status = "SUSPENDED"
    assert client.post("/api/v1/resources", json=ROOM, headers=headers).status_code == 401
    db.add.assert_not_called()


@pytest.mark.parametrize("changes", [
    {"name": " "}, {"category": ""}, {"location": "x" * 121},
    {"capacity": None}, {"capacity": 0}, {"capacity": True}, {"capacity": 2147483648},
    {"equipmentType": "camera"}, {"kind": "room"}, {"status": "RESERVED"},
    {"features": [""]}, {"features": [None]}, {"features": [["projector"]]},
    {"id": "42"}, {"createdAt": "2026-09-01"}, {"role": "administrator"},
])
def test_invalid_room_never_writes(api, changes):
    client, db, headers = api
    assert client.post("/api/v1/resources", json={**ROOM, **changes},
                       headers=headers).status_code == 422
    db.add.assert_not_called()


@pytest.mark.parametrize("changes", [{"capacity": 2}, {"equipmentType": None},
                                     {"equipmentType": " "}])
def test_invalid_equipment_never_writes(api, changes):
    client, db, headers = api
    assert client.post("/api/v1/resources", json={**EQUIPMENT, **changes},
                       headers=headers).status_code == 422
    db.add.assert_not_called()


def test_normalization_and_operational_status(api):
    client, db, headers = api
    body = {**ROOM, "name": " Room ", "features": [" Wi-Fi ", "wi-fi", "Projector"],
            "status": "MAINTENANCE"}
    response = client.post("/api/v1/resources", json=body, headers=headers)
    assert response.status_code == 201
    assert response.json()["name"] == "Room"
    assert response.json()["features"] == ["wi-fi", "projector"]
    assert db.add.call_args.args[0].status == "MAINTENANCE"


def test_failed_write_rolls_back():
    db = Mock(spec=Session)
    db.commit.side_effect = SQLAlchemyError("database unavailable")
    with pytest.raises(SQLAlchemyError):
        add_resource(db, ResourceCreate(**ROOM))
    db.rollback.assert_called_once()
    db.refresh.assert_not_called()


@pytest.mark.parametrize("body, field", [
    ({**ROOM, "capacity": 0}, "capacity"),
    ({**ROOM, "equipmentType": "camera"}, "body"),
    ({**ROOM, "features": [None]}, "features.0"),
    ({**ROOM, "name": "bad\x00name"}, "name"),
    ({**ROOM, "category": "bad\x00category"}, "category"),
    ({**ROOM, "location": "bad\x00location"}, "location"),
    ({**EQUIPMENT, "equipmentType": "bad\x00type"}, "equipmentType"),
    ({**ROOM, "features": ["bad\x00feature"]}, "features"),
])
def test_validation_uses_shared_error_contract(api, body, field):
    client, db, headers = api
    response = client.post("/api/v1/resources", json=body, headers=headers)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "VALIDATION_ERROR"
    assert detail["message"]
    assert detail["fieldErrors"][0]["field"] == field
    assert detail["fieldErrors"][0]["code"]
    assert detail["fieldErrors"][0]["message"]
    assert response.headers["cache-control"] == "no-store"
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_malformed_json_uses_shared_error_contract(api):
    client, db, headers = api
    response = client.post("/api/v1/resources", content="{",
                           headers={**headers, "Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
    db.add.assert_not_called()


def test_database_failure_is_json_and_does_not_expose_input(api, caplog):
    client, db, headers = api
    db.commit.side_effect = SQLAlchemyError("private submitted data and SQL")
    response = client.post("/api/v1/resources", json=ROOM, headers=headers)
    assert response.status_code == 500
    assert response.json() == {"detail": {
        "code": "INTERNAL_ERROR", "message": "Something went wrong. Please try again.",
        "fieldErrors": [],
    }}
    assert response.headers["cache-control"] == "no-store"
    assert "private submitted data" not in caplog.text
    db.rollback.assert_called_once()


def test_api_creation_with_real_database_roles(catalog_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "jwt_secret", "test-resource-creation-secret-32-bytes")
    with Session(catalog_db) as db:
        admin = User(name="Admin", email="creation-admin@example.com", password_hash="unused",
                     role="administrator", status="ACTIVE")
        student = User(name="Student", email="creation-student@example.com", password_hash="unused",
                       role="student", status="ACTIVE")
        db.add_all([admin, student])
        db.commit()
        admin_id, student_id = admin.id, student.id

    def database_session():
        with Session(catalog_db) as db:
            yield db

    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = database_session
    with TestClient(app) as client:
        assert client.post("/api/v1/resources", json=ROOM).status_code == 401
        student_headers = {"Authorization": f"Bearer {create_access_token(student_id)}"}
        assert client.post("/api/v1/resources", json=ROOM,
                           headers=student_headers).status_code == 403
        admin_headers = {"Authorization": f"Bearer {create_access_token(admin_id)}"}
        for body in [ROOM, EQUIPMENT]:
            response = client.post("/api/v1/resources", json=body, headers=admin_headers)
            assert response.status_code == 201
            with Session(catalog_db) as db:
                saved = db.get(Resource, int(response.json()["id"]))
                assert saved.name == body["name"] and saved.kind == body["kind"]
                assert saved.status == "ACTIVE"
        # An existing token must stop granting creation after a database role change.
        with Session(catalog_db) as db:
            db.get(User, admin_id).role = "student"
            db.commit()
        assert client.post("/api/v1/resources", json=ROOM,
                           headers=admin_headers).status_code == 403


def test_created_resource_persists_in_postgresql(catalog_db):  # noqa: F811
    # Reuse the isolated, migrated PostgreSQL fixture from the migration suite.
    with Session(catalog_db) as db:
        resource = add_resource(db, ResourceCreate(**EQUIPMENT))
        resource_id = resource.id
    with Session(catalog_db) as db:
        saved = db.get(Resource, resource_id)
        assert saved.name == "Camera" and saved.equipment_type == "camera"
        assert saved.status == "ACTIVE" and saved.capacity is None
