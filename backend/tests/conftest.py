"""Shared fixtures for the PostgreSQL-backed suites.

Each module using `db` gets its own schema migrated to head, so suites never
share rows and can run in any order. Requires MIGRATION_TEST_DATABASE_URL;
without it the suites skip (same contract as the migration tests).
"""

import os
import subprocess
import sys
from collections.abc import Callable, Generator
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


def _alembic(database_url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": database_url}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture(scope="module")
def db() -> Generator[Engine]:
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL checks")
    schema = f"test_{uuid4().hex}"
    admin = create_engine(database_url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        _alembic(url.render_as_string(hide_password=False), "upgrade", "head")
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def make_user(db: Engine) -> Callable[[], int]:
    def make() -> int:
        with db.begin() as conn:
            return conn.execute(
                text("INSERT INTO users (email, password_hash, name) "
                     "VALUES (:email, 'test-hash', 'Test User') RETURNING id"),
                {"email": f"user-{uuid4().hex}@example.com"},
            ).scalar_one()

    return make


@pytest.fixture()
def make_resource(db: Engine) -> Callable[..., int]:
    def make(status: str = "ACTIVE") -> int:
        with db.begin() as conn:
            return conn.execute(
                text("INSERT INTO resources (category, kind, name, location, capacity, status) "
                     "VALUES ('study', 'ROOM', :name, 'Library', 4, :status) RETURNING id"),
                {"name": f"Room {uuid4().hex[:8]}", "status": status},
            ).scalar_one()

    return make
