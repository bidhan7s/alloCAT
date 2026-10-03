"""Real registration/login/JWT flow against migrated PostgreSQL in a disposable schema."""

import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.db import get_db
from app.modules.auth import security
from app.modules.users.models import User

PASSWORD = "A campus integration passphrase!"


@pytest.fixture(scope="module")
def auth_database() -> Generator[Engine]:
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL authentication checks")
    schema = f"test_auth_{uuid4().hex}"
    admin = create_engine(database_url)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=Path(__file__).resolve().parents[2],
            env={**os.environ, "DATABASE_URL": url.render_as_string(hide_password=False)},
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def client(auth_database: Engine, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setattr(security.settings, "jwt_secret", "integration-tests-only-secret-" * 2)
    app = FastAPI()
    app.include_router(api_router)

    def test_db() -> Generator[Session]:
        with Session(auth_database) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str):
    return client.post("/api/v1/auth/register", json={
        "name": " Campus Student ", "email": email, "password": PASSWORD,
        "role": "administrator",
    })


def test_register_login_and_access_protected_routes(client: TestClient, auth_database: Engine) -> None:
    email = f"student-{uuid4().hex}@example.com"
    registered = register(client, f" {email.upper()} ")
    assert registered.status_code == 201
    profile = registered.json()
    assert profile == {
        "id": profile["id"], "name": "Campus Student", "email": email, "role": "student",
    }
    assert profile["id"].isdigit() and int(profile["id"]) > 0
    with Session(auth_database) as db:
        user = db.get(User, int(profile["id"]))
        assert user.status == "ACTIVE"
        assert user.password_hash.startswith("$argon2id$")
        assert security.verify_password(user.password_hash, PASSWORD)
    login = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == profile
    assert client.get("/api/v1/resources", headers=headers).status_code == 200
    assert client.get("/api/v1/users/me").status_code == 401


def test_duplicate_canonical_email_leaves_one_user_and_original_password(
    client: TestClient, auth_database: Engine
) -> None:
    email = f"duplicate-{uuid4().hex}@example.com"
    assert register(client, email).status_code == 201
    duplicate = client.post("/api/v1/auth/register", json={
        "name": "Another Person", "email": f" {email.upper()} ",
        "password": "A different campus passphrase!",
    })
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "EMAIL_ALREADY_REGISTERED"
    with Session(auth_database) as db:
        assert db.scalar(select(func.count()).select_from(User).where(User.email == email)) == 1
    assert client.post("/api/v1/auth/login", json={
        "email": email, "password": PASSWORD,
    }).status_code == 200


def test_wrong_password_and_unknown_email_have_identical_responses(client: TestClient) -> None:
    email = f"credentials-{uuid4().hex}@example.com"
    assert register(client, email).status_code == 201
    wrong = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"})
    unknown = client.post("/api/v1/auth/login", json={
        "email": f"unknown-{uuid4().hex}@example.com", "password": PASSWORD,
    })
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["detail"]["code"] == "INVALID_CREDENTIALS"
