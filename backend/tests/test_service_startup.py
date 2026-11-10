"""Exercise real API startup and offline migrations in clean subprocesses."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "backend-startup-test-" + "a" * 32
API_START = """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    assert client.get('/health/live').status_code == 200
"""


def environment(value):
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend") + os.pathsep + os.environ.get("PYTHONPATH", ""),
        "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        "JWT_SECRET": "backend-startup-jwt-test-" * 3,
    }
    env.pop("BACKEND_INTERNAL_TOKEN", None)
    if value is not None:
        env["BACKEND_INTERNAL_TOKEN"] = value
    return env


@pytest.mark.parametrize("value", [None, "", " \t", TOKEN, TOKEN + "!"])
def test_api_validates_service_credentials_at_startup(tmp_path, value):
    result = subprocess.run(
        [sys.executable, "-c", API_START], cwd=tmp_path, env=environment(value),
        capture_output=True, text=True, timeout=20,
    )
    if value == TOKEN:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0
        assert "BACKEND_INTERNAL_TOKEN" in result.stderr or "backend_internal_token" in result.stderr
    assert TOKEN not in result.stdout + result.stderr


@pytest.mark.parametrize("value", [None, ""])
def test_offline_migrations_do_not_require_service_credentials(value):
    env = environment(value)
    env["JWT_SECRET"] = ""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head", "--sql"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "CREATE TABLE" in result.stdout
