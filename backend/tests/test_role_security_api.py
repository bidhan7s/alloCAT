"""Exercise real API routers, password checks, JWT validation, and role dependencies.

Only the database session is replaced in fast tests. The PostgreSQL test uses
the existing opt-in migrated-schema fixture for persistence checks.
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import settings
from app.core.db import get_db
from app.models.resource import Resource
from app.modules.auth.security import (
    ACCESS_TOKEN_SECONDS,
    TOKEN_AUDIENCE,
    TOKEN_ISSUER,
    create_access_token,
    hash_password,
    verify_password,
)
from app.modules.users.models import User
from test_resource_migration import catalog_db  # noqa: F401


PASSWORD = "long student test passphrase"
REGISTRATION = {"name": "Student", "email": "student@example.com", "password": PASSWORD}
ROOM = {
    "name": "Role test room", "kind": "ROOM", "category": "study_room",
    "location": "Library", "capacity": 4,
}
START = datetime.now(UTC) + timedelta(days=1)
BOOKING = {
    "resourceId": 1, "startTime": START.isoformat(),
    "endTime": (START + timedelta(hours=1)).isoformat(),
}
PROTECTED_ACTIONS = [
    ("GET", "/api/v1/users/me", None),
    ("GET", "/api/v1/resources", None),
    ("GET", "/api/v1/resources/1", None),
    ("GET", "/api/v1/resources/availability", None),
    ("POST", "/api/v1/resources", ROOM),
    ("POST", "/api/v1/reservations", BOOKING),
]


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(PASSWORD)


@pytest.fixture
def api(monkeypatch, password_hash):
    monkeypatch.setattr(settings, "jwt_secret", "scrum52-test-only-secret-at-least-32-bytes")
    student = User(id=7, name="Student", email="student@example.com",
                   password_hash=password_hash, role="student", status="ACTIVE")
    admin = User(id=8, name="Admin", email="admin@example.com",
                 password_hash=password_hash, role="administrator", status="ACTIVE")
    users = {student.id: student, admin.id: admin}
    db = Mock(spec=Session)
    db.get.side_effect = lambda model, user_id: users.get(user_id)
    db.scalar.return_value = student

    def refresh(record):
        if isinstance(record, User):
            record.id = 9
            users[record.id] = record
        else:
            record.id = 10
            record.created_at = record.updated_at = datetime.now(UTC)

    db.refresh.side_effect = refresh
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db, users


def bearer(user_id):
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def assert_no_writes(db):
    db.add.assert_not_called()
    db.commit.assert_not_called()
    db.flush.assert_not_called()
    db.execute.assert_not_called()


def assert_auth_error(response, status, code):
    assert response.status_code == status
    detail = response.json()["detail"]
    assert detail["code"] == code
    assert detail["message"]
    assert detail["fieldErrors"] == []
    assert response.headers["cache-control"] == "no-store"
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"
    else:
        assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("injected", [
    {}, {"role": "administrator"}, {"role": "student"}, {"role": "admin"},
    {"role": None}, {"role": True}, {"role": 1},
    {"role": ["administrator"]}, {"role": {"name": "administrator"}},
])
def test_registration_role_input_always_creates_student(api, injected):
    client, db, _ = api
    response = client.post("/api/v1/auth/register", json=REGISTRATION | injected)

    assert response.status_code == 201
    assert response.json() == {
        "id": "9", "name": "Student", "email": "student@example.com", "role": "student",
    }
    saved = db.add.call_args.args[0]
    assert (saved.role, saved.status) == ("student", "ACTIVE")
    assert verify_password(saved.password_hash, PASSWORD)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(saved)
    assert not response.cookies

    db.reset_mock()
    headers = bearer(saved.id)
    assert client.get("/api/v1/users/me", headers=headers).json()["role"] == "student"
    denied = client.post("/api/v1/resources", json=ROOM, headers=headers)
    assert_auth_error(denied, 403, "FORBIDDEN")
    assert_no_writes(db)


@pytest.mark.parametrize("field,value", [("status", "ACTIVE"), ("id", 8),
                                         ("isAdmin", True), ("permissions", ["administrator"])])
def test_registration_rejects_other_privileged_fields(api, field, value):
    client, db, _ = api
    response = client.post("/api/v1/auth/register", json=REGISTRATION | {field: value})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "VALIDATION_ERROR"
    assert {"field": field, "code": "UNEXPECTED_FIELD",
            "message": "This field is not allowed."} in detail["fieldErrors"]
    assert_no_writes(db)


@pytest.mark.parametrize("user_id", [7, 8])
def test_login_and_me_preserve_database_role(api, user_id):
    client, db, users = api
    user = users[user_id]
    db.scalar.return_value = user
    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['accessToken']}"}
    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == {"id": str(user.id), "name": user.name,
                         "email": user.email, "role": user.role}
    assert_no_writes(db)


def test_login_rejects_administrator_role_input(api):
    client, db, _ = api
    response = client.post("/api/v1/auth/login", json={
        "email": REGISTRATION["email"], "password": PASSWORD, "role": "administrator",
    })
    assert response.status_code == 422
    assert response.json()["detail"]["fieldErrors"][0]["field"] == "role"
    db.scalar.assert_not_called()
    assert_no_writes(db)


@pytest.mark.parametrize("method,path,body", PROTECTED_ACTIONS)
@pytest.mark.parametrize("headers,code", [({}, "AUTHENTICATION_REQUIRED"),
                                         ({"Authorization": "Bearer invalid"}, "INVALID_TOKEN")])
def test_protected_actions_require_valid_authentication(api, method, path, body, headers, code):
    client, db, _ = api
    response = client.request(method, path, json=body, headers=headers)
    assert_auth_error(response, 401, code)
    db.get.assert_not_called()
    db.scalar.assert_not_called()
    assert_no_writes(db)


@pytest.mark.parametrize("injection", ["body", "header", "query"])
def test_student_cannot_create_resource_by_spoofing_role(api, injection):
    client, db, users = api
    body, headers, params = dict(ROOM), bearer(7), {}
    if injection == "body":
        body["role"] = "administrator"
    elif injection == "header":
        headers["X-Role"] = "administrator"
    else:
        params["role"] = "administrator"
    response = client.post("/api/v1/resources", json=body, headers=headers, params=params)
    assert_auth_error(response, 403, "FORBIDDEN")
    assert users[7].role == "student"
    assert_no_writes(db)


def test_administrator_can_create_resource(api):
    client, db, _ = api
    response = client.post("/api/v1/resources", json=ROOM, headers=bearer(8))
    assert response.status_code == 201
    assert response.json()["name"] == ROOM["name"]
    assert isinstance(db.add.call_args.args[0], Resource)
    db.commit.assert_called_once()


def claims(user_id):
    issued_at = int(datetime.now(UTC).timestamp())
    return {"sub": str(user_id), "iat": issued_at, "exp": issued_at + ACCESS_TOKEN_SECONDS,
            "iss": TOKEN_ISSUER, "aud": TOKEN_AUDIENCE, "role": "administrator"}


def test_signed_administrator_claim_cannot_override_student_database_role(api):
    client, db, _ = api
    token = jwt.encode(claims(7), settings.require_jwt_secret(), algorithm="HS256")
    response = client.post("/api/v1/resources", json=ROOM,
                           headers={"Authorization": f"Bearer {token}"})
    assert_auth_error(response, 403, "FORBIDDEN")
    db.get.assert_called_once_with(User, 7)
    assert_no_writes(db)


def test_expired_administrator_token_cannot_create_resource(api):
    client, db, _ = api
    payload = claims(8)
    payload["iat"] -= ACCESS_TOKEN_SECONDS + 1
    payload["exp"] -= ACCESS_TOKEN_SECONDS + 1
    token = jwt.encode(payload, settings.require_jwt_secret(), algorithm="HS256")
    response = client.post("/api/v1/resources", json=ROOM,
                           headers={"Authorization": f"Bearer {token}"})
    assert_auth_error(response, 401, "TOKEN_EXPIRED")
    db.get.assert_not_called()
    assert_no_writes(db)


@pytest.mark.parametrize("attack", ["wrong-signature", "unsigned", "changed-subject"])
def test_forged_administrator_tokens_are_rejected_before_database_lookup(api, attack):
    client, db, _ = api
    if attack == "wrong-signature":
        token = jwt.encode(claims(8), "attacker-key-at-least-thirty-two-bytes", algorithm="HS256")
    elif attack == "unsigned":
        token = jwt.encode(claims(8), "", algorithm="none")
    else:
        # Replace the student's payload with an administrator subject, retaining
        # the original signature, as a browser-side token edit would do.
        original = create_access_token(7).split(".")
        original[1] = jwt.encode(claims(8), "attacker-key-at-least-thirty-two-bytes",
                                 algorithm="HS256").split(".")[1]
        token = ".".join(original)
    response = client.post("/api/v1/resources", json=ROOM,
                           headers={"Authorization": f"Bearer {token}"})
    assert_auth_error(response, 401, "INVALID_TOKEN")
    db.get.assert_not_called()
    assert_no_writes(db)


def test_existing_token_loses_admin_access_immediately_after_demotion(api):
    client, db, users = api
    headers = bearer(8)
    assert client.post("/api/v1/resources", json=ROOM, headers=headers).status_code == 201
    users[8].role = "student"
    db.reset_mock()
    assert client.get("/api/v1/users/me", headers=headers).json()["role"] == "student"
    response = client.post("/api/v1/resources", json=ROOM, headers=headers)
    assert_auth_error(response, 403, "FORBIDDEN")
    assert_no_writes(db)


@pytest.mark.parametrize("account_state", ["SUSPENDED", "deleted"])
@pytest.mark.parametrize("method,path,body", PROTECTED_ACTIONS)
def test_existing_admin_token_cannot_access_protected_actions_after_revocation(
    api, account_state, method, path, body,
):
    client, db, users = api
    headers = bearer(8)
    if account_state == "deleted":
        del users[8]
    else:
        users[8].status = account_state
    response = client.request(method, path, json=body, headers=headers)
    assert_auth_error(response, 401, "INVALID_TOKEN")
    assert_no_writes(db)


@pytest.mark.parametrize("method", ["PATCH", "PUT"])
def test_current_user_endpoint_does_not_allow_self_promotion(api, method):
    client, db, users = api
    headers = bearer(7)
    response = client.request(method, "/api/v1/users/me",
                              json={"role": "administrator"}, headers=headers)
    assert response.status_code == 405
    assert users[7].role == "student"
    assert client.get("/api/v1/users/me", headers=headers).json()["role"] == "student"
    assert_auth_error(client.post("/api/v1/resources", json=ROOM, headers=headers), 403, "FORBIDDEN")
    assert_no_writes(db)


def test_role_injection_and_demotion_with_persisted_accounts(
    catalog_db, monkeypatch, password_hash,  # noqa: F811
):
    monkeypatch.setattr(settings, "jwt_secret", "scrum52-test-only-secret-at-least-32-bytes")

    def database_session():
        with Session(catalog_db) as db:
            yield db

    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = database_session
    email = f"role-student-{uuid4().hex}@example.com"
    admin_email = f"role-admin-{uuid4().hex}@example.com"
    with Session(catalog_db) as db:
        admin = User(name="Admin", email=admin_email, password_hash=password_hash,
                     role="administrator", status="ACTIVE")
        db.add(admin)
        db.commit()
        admin_id = admin.id
        original_count = db.scalar(select(func.count()).select_from(Resource))

    with TestClient(app) as client:
        registered = client.post("/api/v1/auth/register", json={
            **REGISTRATION, "email": email, "role": "administrator",
        })
        assert registered.status_code == 201
        student_id = int(registered.json()["id"])
        with Session(catalog_db) as db:
            saved = db.get(User, student_id)
            assert (saved.role, saved.status) == ("student", "ACTIVE")
            assert verify_password(saved.password_hash, PASSWORD)

        tokens = {}
        for user_email, user_id, role in [(email, student_id, "student"),
                                          (admin_email, admin_id, "administrator")]:
            login = client.post("/api/v1/auth/login", json={"email": user_email, "password": PASSWORD})
            assert login.status_code == 200
            tokens[role] = {"Authorization": f"Bearer {login.json()['accessToken']}"}
            me = client.get("/api/v1/users/me", headers=tokens[role])
            assert me.status_code == 200
            assert (me.json()["id"], me.json()["role"]) == (str(user_id), role)

        assert_auth_error(client.post("/api/v1/resources", json=ROOM,
                                      headers=tokens["student"]), 403, "FORBIDDEN")
        with Session(catalog_db) as db:
            assert db.scalar(select(func.count()).select_from(Resource)) == original_count

        created = client.post("/api/v1/resources", json=ROOM, headers=tokens["administrator"])
        assert created.status_code == 201
        with Session(catalog_db) as db:
            assert db.get(Resource, int(created.json()["id"])).name == ROOM["name"]
            db.get(User, admin_id).role = "student"
            db.commit()
        assert_auth_error(client.post("/api/v1/resources", json=ROOM,
                                      headers=tokens["administrator"]), 403, "FORBIDDEN")
        with Session(catalog_db) as db:
            assert db.scalar(select(func.count()).select_from(Resource)) == original_count + 1
            assert db.get(User, student_id).role == "student"
            assert db.get(User, admin_id).role == "student"
