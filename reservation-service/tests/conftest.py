"""Shared isolated PostgreSQL storage for notification checks."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def notification_storage():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL for notification PostgreSQL checks")
    admin = create_engine(database_url)
    schema = "test_notifications_" + uuid4().hex
    url = make_url(database_url).update_query_dict(
        {"options": f"-csearch_path={schema},public"}
    ).render_as_string(hide_password=False)
    engine = create_engine(url)

    def migrate(*args):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],
            cwd=ROOT, env={**os.environ, "DATABASE_URL": url},
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr

    try:
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        migrate("upgrade", "0003_protected_queue_storage")
        # A pre-existing booking must survive both migration directions.
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO reservations (user_id, resource_id, start_time, end_time) "
                "VALUES (7, 1, '2030-01-06 14:00:00+00', '2030-01-06 15:00:00+00')"
            ))
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time FROM reservations"
            ))
        migrate("upgrade", "head")
        yield engine, migrate
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def notification_db(notification_storage):
    engine, _ = notification_storage
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE notifications RESTART IDENTITY"))
    with Session(engine) as session:
        yield session
