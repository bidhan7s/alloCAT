"""Real Reservation adapter → Backend HTTP → PostgreSQL, in a temporary schema."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.internal_clients import fetch_internal_account, fetch_internal_resource

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def live_backend():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL for real internal HTTP checks")
    assert (ROOT / "alembic.ini").is_file() and (ROOT / "backend" / "app" / "main.py").is_file(), (
        "Internal HTTP checks require Backend source and root migrations beside reservation-service; "
        "build reservation-service/Dockerfile.test from the repository root"
    )
    schema = f"test_internal_http_{uuid4().hex}"
    admin = create_engine(database_url)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    process = None
    try:
        token = "internal-http-backend-test-" + uuid4().hex
        environment = {
            **os.environ, "DATABASE_URL": url.render_as_string(hide_password=False),
            "BACKEND_INTERNAL_TOKEN": token, "JWT_SECRET": "internal-http-jwt-tests-" * 3,
        }
        migration = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", "head"],
            cwd=ROOT, env=environment, capture_output=True, text=True, timeout=60,
        )
        assert migration.returncode == 0, migration.stdout + migration.stderr
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
             "--port", str(port), "--log-level", "error", "--no-access-log"],
            cwd=ROOT / "backend", env=environment,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        origin = f"http://127.0.0.1:{port}"
        with httpx.Client(timeout=0.5) as probe:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                assert process.poll() is None, "Backend exited during test startup"
                try:
                    if probe.get(f"{origin}/health/live").status_code == 200:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail("Backend did not become ready")
        settings = Settings(
            _env_file=None, database_url=url.render_as_string(hide_password=False),
            backend_api_url=origin, backend_internal_token=token,
        )
        yield engine, settings
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def test_background_reads_recheck_current_state_over_http(live_backend):
    engine, settings = live_backend
    with engine.begin() as connection:
        user_id = connection.scalar(text(
            "INSERT INTO users (email, name, password_hash) "
            "VALUES (:email, 'Internal test', 'test-only-not-a-password') RETURNING id"
        ), {"email": f"internal-{uuid4().hex}@example.com"})
        resource_id = connection.scalar(text(
            "INSERT INTO resources (category, kind, name, location, capacity) "
            "VALUES ('study', 'ROOM', 'Internal HTTP fixture', 'Test lab', 4) RETURNING id"
        ))
    with httpx.Client() as client:
        assert fetch_internal_account(user_id, client, settings).status == "ACTIVE"
        assert fetch_internal_resource(resource_id, client, settings).kind == "ROOM"
        with engine.begin() as connection:
            connection.execute(text("UPDATE users SET status='SUSPENDED' WHERE id=:id"),
                               {"id": user_id})
            connection.execute(text("UPDATE resources SET status='RETIRED' WHERE id=:id"),
                               {"id": resource_id})
        assert fetch_internal_account(user_id, client, settings).status == "SUSPENDED"
        assert fetch_internal_resource(resource_id, client, settings).status == "RETIRED"
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE id=:id"), {"id": user_id})
        assert fetch_internal_account(user_id, client, settings) is None
        response = client.get(f"{str(settings.backend_api_url).rstrip('/')}/api/v1/users/me",
                              headers={"Authorization": (
                                  f"Service {settings.backend_internal_token.get_secret_value()}"
                              )})
        assert response.status_code == 401


def test_rejected_service_credential_is_a_retryable_dependency_failure(live_backend):
    _, configured = live_backend
    settings = configured.model_copy(update={
        "backend_internal_token": SecretStr("wrong-service-test-" + "b" * 32),
    })
    with httpx.Client() as client:
        with pytest.raises(HTTPException) as error:
            fetch_internal_account(1, client, settings)
    assert error.value.status_code == 503
    assert error.value.detail["retryable"] is True
    assert "WWW-Authenticate" not in error.value.headers
