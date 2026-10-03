"""HTTP authentication contracts with real hashes/JWTs and an isolated session double.

PostgreSQL persistence and uniqueness are checked in test_auth_integration.py.
The current-user dependency, auth services, and token validation are never bypassed.
"""

from collections.abc import Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.db import get_db
from app.modules.auth import security
from app.modules.users.models import User

PASSWORD = "A campus test passphrase!"
TEST_SECRET = "api-authentication-tests-only-secret-" * 2


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, MagicMock]]:
    monkeypatch.setattr(security.settings, "jwt_secret", TEST_SECRET)
    db = MagicMock(spec=Session)
    db.scalar.return_value = None
    db.get.return_value = None
    db.add.side_effect = lambda user: setattr(user, "id", 42)
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db


@pytest.fixture
def active_user() -> User:
    return User(
        id=42, name="Campus Student", email="student@example.com", role="student",
        status="ACTIVE", password_hash=security.hash_password(PASSWORD),
    )


def assert_unauthorized(response, code: str) -> None:
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["detail"]["code"] == code
    assert response.json()["detail"]["fieldErrors"] == []


def test_registration_normalizes_profile_hashes_password_and_ignores_role(api) -> None:
    client, db = api
    response = client.post("/api/v1/auth/register", json={
        "name": " Campus Student ", "email": " STUDENT@Example.com ",
        "password": PASSWORD, "role": "administrator",
    })
    assert response.status_code == 201
    assert response.json() == {
        "id": "42", "name": "Campus Student", "email": "student@example.com", "role": "student",
    }
    assert response.headers["cache-control"] == "no-store"
    assert not response.cookies
    user = db.add.call_args.args[0]
    assert user.status == "ACTIVE"
    assert security.verify_password(user.password_hash, PASSWORD)
    assert user.password_hash not in response.text
    db.commit.assert_called_once()


def test_duplicate_email_returns_conflict_and_rolls_back(api) -> None:
    client, db = api
    db.commit.side_effect = IntegrityError(
        "INSERT", {}, SimpleNamespace(diag=SimpleNamespace(constraint_name="uq_users_email"))
    )
    response = client.post("/api/v1/auth/register", json={
        "name": "Student", "email": "student@example.com", "password": PASSWORD,
    })
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert response.json()["detail"]["fieldErrors"][0]["code"] == "ALREADY_REGISTERED"
    assert response.headers["cache-control"] == "no-store"
    db.rollback.assert_called_once()


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_login_token_grants_access_to_current_user(api, active_user: User, role: str) -> None:
    client, db = api
    active_user.role = role
    db.scalar.return_value = active_user
    db.get.return_value = active_user
    response = client.post("/api/v1/auth/login", json={
        "email": " STUDENT@Example.com ", "password": PASSWORD,
    })
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert not response.cookies
    payload = response.json()
    assert set(payload) == {"accessToken", "tokenType", "expiresIn"}
    assert payload["tokenType"] == "bearer"
    assert payload["expiresIn"] == 1800
    assert security.decode_access_token(payload["accessToken"]) == active_user.id
    # Check the actual repository lookup receives the normalized email.
    assert db.scalar.call_args.args[0].compile().params == {"email_1": "student@example.com"}
    me = client.get("/api/v1/users/me", headers={
        "Authorization": f"Bearer {payload['accessToken']}",
    })
    assert me.status_code == 200
    assert me.json() == {
        "id": "42", "name": active_user.name, "email": active_user.email, "role": role,
    }
    assert me.headers["cache-control"] == "no-store"
    db.get.assert_called_once_with(User, 42)


@pytest.mark.parametrize("case", ["unknown_email", "wrong_password", "suspended"])
def test_rejected_login_uses_generic_error(api, active_user: User, case: str) -> None:
    client, db = api
    if case == "suspended":
        active_user.status = "SUSPENDED"
    db.scalar.return_value = None if case == "unknown_email" else active_user
    response = client.post("/api/v1/auth/login", json={
        "email": "student@example.com", "password": "wrong" if case == "wrong_password" else PASSWORD,
    })
    assert_unauthorized(response, "INVALID_CREDENTIALS")
    assert response.json()["detail"]["message"] == "Email or password is incorrect."
    assert PASSWORD not in response.text
    assert active_user.password_hash not in response.text


@pytest.mark.parametrize("path", [
    "/api/v1/users/me", "/api/v1/resources", "/api/v1/resources/1",
    "/api/v1/resources/availability",
])
def test_protected_routes_reject_anonymous_requests(api, path: str) -> None:
    client, db = api
    assert_unauthorized(client.get(path), "AUTHENTICATION_REQUIRED")
    db.get.assert_not_called()
    db.scalar.assert_not_called()


def test_reservation_creation_requires_authentication(api) -> None:
    client, db = api
    response = client.post("/api/v1/reservations", json={
        "resourceId": 1, "startTime": "2030-01-01T12:00:00Z",
        "endTime": "2030-01-01T13:00:00Z",
    })
    assert_unauthorized(response, "AUTHENTICATION_REQUIRED")
    db.get.assert_not_called()
    db.add.assert_not_called()


@pytest.mark.parametrize("header", ["", "Basic abc", "Bearer", "Bearer not.a.jwt"])
def test_malformed_authorization_is_rejected_before_user_lookup(api, header: str) -> None:
    client, db = api
    assert_unauthorized(
        client.get("/api/v1/users/me", headers={"Authorization": header}), "INVALID_TOKEN"
    )
    db.get.assert_not_called()


@pytest.mark.parametrize("kind,code", [
    ("wrong_signature", "INVALID_TOKEN"), ("expired", "TOKEN_EXPIRED"),
])
def test_invalid_or_expired_jwt_cannot_access_protected_route(api, kind: str, code: str) -> None:
    client, db = api
    now = int(datetime.now(UTC).timestamp())
    issued_at = now - 1801 if kind == "expired" else now
    token = jwt.encode({
        "sub": "42", "iat": issued_at, "exp": issued_at + 1800,
        "iss": "allocat-api", "aud": "allocat-web",
    }, TEST_SECRET if kind == "expired" else "wrong-secret-" * 4, algorithm="HS256")
    assert_unauthorized(
        client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}), code
    )
    db.get.assert_not_called()


@pytest.mark.parametrize("state", ["deleted", "suspended"])
def test_existing_token_is_rejected_after_account_becomes_unavailable(
    api, active_user: User, state: str
) -> None:
    client, db = api
    token = security.create_access_token(active_user.id)
    active_user.status = "SUSPENDED"
    db.get.return_value = None if state == "deleted" else active_user
    assert_unauthorized(client.get("/api/v1/users/me", headers={
        "Authorization": f"Bearer {token}",
    }), "INVALID_TOKEN")


@pytest.mark.parametrize("field,value", [
    ("name", " "), ("email", "invalid"), ("password", "short"), ("password", None),
])
def test_invalid_registration_never_persists_or_echoes_password(api, field: str, value) -> None:
    client, db = api
    response = client.post("/api/v1/auth/register", json={
        "name": "Student", "email": "student@example.com", "password": PASSWORD, field: value,
    })
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
    assert response.json()["detail"]["fieldErrors"][0]["field"] == field
    assert PASSWORD not in response.text
    db.add.assert_not_called()
    db.commit.assert_not_called()
