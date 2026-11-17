"""Repeated shared-database migrations retain Backend and Waitlist rows."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


def run_command(args: list[str], database_url: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        check=False,
        env={
            **os.environ,
            "DATABASE_URL": database_url,
            "WAITLIST_DATABASE_URL": database_url,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result


def upgrade_both(database_url: str) -> None:
    for config in (ROOT / "alembic.ini", ROOT / "waitlist" / "alembic.ini"):
        run_command(["-m", "alembic", "-c", str(config), "upgrade", "head"], database_url)


def test_shared_migration_reupgrade_preserves_backend_and_waitlist_rows() -> None:
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL migration checks")

    schema = f"test_shared_migrations_{uuid4().hex}"
    admin = create_engine(database_url)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = None
    try:
        url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
        isolated_url = url.render_as_string(hide_password=False)
        engine = create_engine(url)
        upgrade_both(isolated_url)
        with engine.begin() as connection:
            user_id = connection.scalar(text(
                "INSERT INTO users (email, password_hash, name) "
                "VALUES ('retained@example.com', 'test-hash', 'Retained User') RETURNING id"
            ))
            entry_id = connection.scalar(text(
                "INSERT INTO waitlist_entries "
                "(user_id, resource_id, desired_start, desired_end) "
                "VALUES (:user_id, 1, '2030-01-06 14:00:00+00', "
                "'2030-01-06 15:00:00+00') RETURNING id"
            ), {"user_id": user_id})

        with engine.connect() as connection:
            user_before = dict(connection.execute(
                text("SELECT * FROM users WHERE id = :id"), {"id": user_id}
            ).mappings().one())
            entry_before = dict(connection.execute(
                text("SELECT * FROM waitlist_entries WHERE id = :id"), {"id": entry_id}
            ).mappings().one())

        upgrade_both(isolated_url)

        with engine.connect() as connection:
            assert dict(connection.execute(
                text("SELECT * FROM users WHERE id = :id"), {"id": user_id}
            ).mappings().one()) == user_before
            assert dict(connection.execute(
                text("SELECT * FROM waitlist_entries WHERE id = :id"), {"id": entry_id}
            ).mappings().one()) == entry_before

        result = run_command(["ci/check_shared_migration_heads.py"], isolated_url)
        assert "Backend migration history at" in result.stdout
        assert "Waitlist migration history at" in result.stdout
    finally:
        if engine is not None:
            engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
