"""Internal reads use service auth, never human identity or cross-service SQL."""

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import Settings, settings
from app.core.db import get_db
from app.models.resource import Resource
from app.modules.auth import security
from app.modules.users.models import User

TOKEN = "backend-read-test-credential-" + "a" * 32
OTHER_TOKEN = "waitlist-queue-test-credential-" + "b" * 32
HEADERS = {"Authorization": f"Service {TOKEN}"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(settings, "backend_internal_token", SecretStr(TOKEN))
    monkeypatch.setattr(settings, "jwt_secret", "internal-api-jwt-test-" * 3)
    db = MagicMock(spec=Session)
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db


@pytest.mark.parametrize("path", ["users/42", "resources/11"])
@pytest.mark.parametrize("authorization", [
    None, "Bearer student-token", f"Bearer {TOKEN}", f"Service {OTHER_TOKEN}",
    "Service", f"Service  {TOKEN}", f"Service {TOKEN} extra", f"Basic {TOKEN}",
])
def test_unauthorized_callers_cannot_read_records(api, path, authorization):
    client, db = api
    response = client.get(f"/api/v1/internal/{path}", headers=(
        {} if authorization is None else {"Authorization": authorization}
    ))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Service"
    assert response.headers["cache-control"] == "no-store"
    db.get.assert_not_called()
    assert TOKEN not in response.text


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_real_user_jwt_is_not_an_internal_credential(api, role):
    client, db = api
    db.get.return_value = User(id=42, role=role, status="ACTIVE")
    token = security.create_access_token(42)
    for scheme in ("Bearer", "Service"):
        response = client.get("/api/v1/internal/users/42", headers={
            "Authorization": f"{scheme} {token}",
        })
        assert response.status_code == 401
    db.get.assert_not_called()


def test_duplicate_authorization_is_rejected(api):
    client, db = api
    response = client.get("/api/v1/internal/users/42", headers=[
        ("Authorization", f"Service {TOKEN}"), ("Authorization", f"Service {TOKEN}"),
    ])
    assert response.status_code == 401
    db.get.assert_not_called()


@pytest.mark.parametrize("status", ["ACTIVE", "SUSPENDED"])
def test_minimal_current_account_snapshot(api, status):
    client, db = api
    db.get.return_value = User(
        id=42, name="Private name", email="private@example.com", password_hash="private-hash",
        role="administrator", status=status,
    )
    response = client.get("/api/v1/internal/users/42", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"id": "42", "role": "administrator", "status": status}
    assert response.headers["cache-control"] == "no-store"
    db.get.assert_called_once_with(User, 42)
    db.commit.assert_not_called()


@pytest.mark.parametrize("status", ["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"])
@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
def test_resource_snapshot_preserves_inventory_vocabulary(api, status, kind):
    client, db = api
    db.get.return_value = Resource(id=11, kind=kind, status=status)
    response = client.get("/api/v1/internal/resources/11", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"id": "11", "kind": kind, "status": status}
    db.get.assert_called_once_with(Resource, 11)


@pytest.mark.parametrize("path,code", [
    ("users/42", "ACCOUNT_NOT_FOUND"), ("resources/11", "RESOURCE_NOT_FOUND"),
])
def test_only_missing_records_are_404(api, path, code):
    client, db = api
    db.get.return_value = None
    response = client.get(f"/api/v1/internal/{path}", headers=HEADERS)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == code


@pytest.mark.parametrize("path", ["users/42", "resources/11"])
def test_database_failure_is_retryable_and_private(api, path):
    client, db = api
    db.get.side_effect = OperationalError("private sql", {}, Exception("private database address"))
    response = client.get(f"/api/v1/internal/{path}", headers=HEADERS)
    assert response.status_code == 503
    assert response.json()["detail"]["retryable"] is True
    assert response.headers["retry-after"] == "5"
    assert "private" not in response.text


@pytest.mark.parametrize("record_id", ["0", "-1", "9223372036854775808", "not-an-id"])
def test_invalid_record_ids_are_structured_and_uncacheable(api, record_id):
    client, db = api
    response = client.get(f"/api/v1/internal/users/{record_id}", headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
    assert response.headers["cache-control"] == "no-store"
    db.get.assert_not_called()


def test_unconfigured_internal_access_fails_closed(api, monkeypatch):
    client, db = api
    monkeypatch.setattr(settings, "backend_internal_token", None)
    response = client.get("/api/v1/internal/users/42", headers=HEADERS)
    assert response.status_code == 503
    assert response.json()["detail"]["retryable"] is True
    db.get.assert_not_called()


def test_service_credential_is_not_a_public_user_token(api):
    client, db = api
    for scheme in ("Service", "Bearer"):
        response = client.get("/api/v1/users/me", headers={
            "Authorization": f"{scheme} {TOKEN}",
        })
        assert response.status_code == 401
    db.get.assert_not_called()


@pytest.mark.parametrize("token", ["short", "a" * 129, "a" * 40 + ".jwt", "a" * 40 + " "])
def test_bad_configuration_is_rejected_without_printing_secret(token):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, backend_internal_token=token)
    assert token not in str(error.value)


def test_credentials_are_redacted_and_optional():
    configured = Settings(_env_file=None, backend_internal_token=TOKEN)
    assert TOKEN not in repr(configured)
    assert TOKEN not in configured.model_dump_json()
    assert Settings(_env_file=None, backend_internal_token="").backend_internal_token is None


def test_service_credential_cannot_reuse_the_jwt_signing_secret():
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, jwt_secret=TOKEN, backend_internal_token=TOKEN)
    assert TOKEN not in str(error.value)


def test_openapi_distinguishes_service_authentication_from_human_bearer(api):
    client, _ = api
    schema = client.get("/openapi.json").json()
    route = schema["paths"]["/api/v1/internal/users/{user_id}"]["get"]
    assert route["security"] == [{"ReservationService": []}]
    assert schema["components"]["securitySchemes"]["ReservationService"]["name"] == "Authorization"
