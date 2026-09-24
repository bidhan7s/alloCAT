"""PostgreSQL integration checks; opt in with MIGRATION_TEST_DATABASE_URL.

Each run uses a unique schema and removes only that schema afterward.
"""

import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
import pytest
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.users.models import User


@pytest.fixture(scope="module")
def migrated_database():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL migration checks")
    schema = f"test_users_{uuid4().hex}"
    admin_engine = create_engine(database_url)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ, DATABASE_URL=url.render_as_string(hide_password=False))

    def migrate(revision):
        subprocess.run(
            [sys.executable, "-m", "alembic", *revision],
            cwd=root,
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )

    try:
        migrate(["upgrade", "0002_users"])
        yield engine
        migrate(["downgrade", "base"])
        with engine.connect() as connection:
            assert "users" not in inspect(connection).get_table_names()
            assert connection.scalar(text("SELECT to_regprocedure('set_users_updated_at()')")) is None
        migrate(["upgrade", "0002_users"])
        with engine.connect() as connection:
            assert "users" in inspect(connection).get_table_names()
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


def test_migration_matches_user_metadata(migrated_database):
    with migrated_database.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={
                "compare_server_default": True,
                "include_name": lambda name, type_, parent_names: (
                    type_ != "table" or name == "users"
                ),
            },
        )
        metadata = MetaData()
        User.__table__.to_metadata(metadata)
        assert compare_metadata(context, metadata) == []


def test_user_defaults_identity_and_timestamp_refresh(migrated_database):
    with Session(migrated_database) as session:
        user = User(name="Student", email="student@example.com", password_hash="test-hash")
        session.add(user)
        session.commit()
        assert user.id > 0
        assert user.role == "student"
        assert user.status == "ACTIVE"
        assert user.created_at.tzinfo is not None
        assert user.updated_at.tzinfo is not None
        # A historical insert makes the trigger assertion deterministic without sleeps.
        user = User(
            name="Old Student", email="historical@example.com", password_hash="test-hash",
            updated_at=datetime(2000, 1, 1, tzinfo=timezone.utc),
        )
        session.add(user)
        session.commit()
        original_created_at = user.created_at
        user.name = "Updated Student"
        session.flush()
        assert user.updated_at.year > 2000
        assert user.created_at == original_created_at
        session.rollback()


@pytest.mark.parametrize("values", [
    {"email": "UPPER@example.com"},
    {"email": " student@example.com "},
    {"name": "   "},
    {"role": "admin"},
    {"status": "active"},
    {"password_hash": None},
])
def test_invalid_user_rejected_by_database(migrated_database, values):
    with Session(migrated_database) as session:
        fields = dict(name="Student", email="valid@example.com", password_hash="test-hash")
        fields.update(values)
        session.add(User(**fields))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_duplicate_email_rejected_by_named_constraint(migrated_database):
    with Session(migrated_database) as session:
        session.add_all([
            User(name="First", email="duplicate@example.com", password_hash="test-hash"),
            User(name="Second", email="duplicate@example.com", password_hash="test-hash"),
        ])
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == "uq_users_email"
        session.rollback()
