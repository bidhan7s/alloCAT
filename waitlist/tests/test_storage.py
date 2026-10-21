"""Storage contracts against real PostgreSQL in disposable, isolated schemas."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import WaitlistEntry
from app.models.waitlist_entry import WAITLIST_STATUSES
from app.repository import list_queue_entries

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2030, 1, 6, 14, tzinfo=UTC)
END = START + timedelta(hours=1)


def migrate(database_url, *args):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],
        cwd=ROOT,
        env={**os.environ, "WAITLIST_DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture(scope="module")
def storage_database():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL storage checks")
    schema = f"test_waitlist_{uuid4().hex}"
    admin = create_engine(database_url)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    migration_url = url.render_as_string(hide_password=False)
    try:
        # Simulate an existing backend migration history/data in the same DB.
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num varchar(32))"))
            connection.execute(text("INSERT INTO alembic_version VALUES ('backend_revision')"))
            connection.execute(text("CREATE TABLE backend_sentinel (id bigint PRIMARY KEY)"))
            connection.execute(text("INSERT INTO backend_sentinel VALUES (42)"))
        migrate(migration_url, "upgrade", "head")
        yield engine, migration_url
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def storage(storage_database):
    engine, _ = storage_database
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_entries RESTART IDENTITY"))
    return engine


def entry(**changes):
    values = dict(user_id=7, resource_id=11, desired_start=START, desired_end=END)
    values.update(changes)
    return WaitlistEntry(**values)


def test_migration_matches_models_and_has_no_cross_service_foreign_keys(storage):
    inspector = inspect(storage)
    assert inspector.get_foreign_keys("waitlist_entries") == []
    columns = {column["name"]: column for column in inspector.get_columns("waitlist_entries")}
    assert set(columns) == {
        "id", "user_id", "resource_id", "desired_start", "desired_end", "status",
        "created_at", "updated_at",
    }
    assert columns["id"]["identity"]["always"] is True
    assert all(not column["nullable"] for column in columns.values())
    for name in ("desired_start", "desired_end", "created_at", "updated_at"):
        assert columns[name]["type"].timezone is True
    indexes = {index["name"]: index for index in inspector.get_indexes("waitlist_entries")}
    assert indexes["uq_waitlist_entries_active_interval"]["unique"] is True
    assert indexes["ix_waitlist_entries_active_queue"]["column_names"] == [
        "resource_id", "desired_start", "desired_end", "created_at", "id",
    ]
    checks = {check["name"] for check in inspector.get_check_constraints("waitlist_entries")}
    assert checks == {
        constraint.name for constraint in WaitlistEntry.__table__.constraints
        if constraint.__class__.__name__ == "CheckConstraint"
    }
    with storage.connect() as connection:
        context = MigrationContext.configure(connection, opts={
            "compare_server_default": True,
            "version_table": "waitlist_alembic_version",
            "include_object": lambda obj, name, type_, reflected, compare_to: (
                type_ != "table" or name in Base.metadata.tables
            ),
        })
        assert compare_metadata(context, Base.metadata) == []


def test_defaults_and_timestamp_refresh_preserve_join_time(storage):
    with Session(storage) as session:
        row = entry(updated_at=datetime(2000, 1, 1, tzinfo=UTC))
        session.add(row)
        session.flush()
        assert row.id > 0 and row.status == "WAITING"
        assert row.created_at.tzinfo is not None
        joined_at = row.created_at
        session.execute(text("UPDATE waitlist_entries SET status = 'CANCELLED' WHERE id = :id"),
                        {"id": row.id})
        session.refresh(row)
        assert row.updated_at.year > 2000
        assert row.created_at == joined_at


def test_server_defaults_work_without_orm(storage):
    with storage.begin() as connection:
        row = connection.execute(text(
            "INSERT INTO waitlist_entries (user_id, resource_id, desired_start, desired_end) "
            "VALUES (7, 11, :start, :end) "
            "RETURNING id, status, created_at, updated_at"
        ), {"start": START, "end": END}).one()
        assert row.id > 0 and row.status == "WAITING"
        assert row.created_at.tzinfo is not None and row.updated_at.tzinfo is not None


def test_identity_cannot_be_supplied(storage):
    with storage.begin() as connection:
        with pytest.raises(DBAPIError):
            connection.execute(text(
                "INSERT INTO waitlist_entries (id, user_id, resource_id, desired_start, desired_end) "
                "VALUES (123, 7, 11, :start, :end)"
            ), {"start": START, "end": END})


@pytest.mark.parametrize("status", WAITLIST_STATUSES)
def test_allowed_statuses(storage, status):
    with Session(storage) as session:
        session.add(entry(status=status))
        session.flush()


@pytest.mark.parametrize("changes, constraint", [
    ({"user_id": 0}, "ck_waitlist_entries_user_id"),
    ({"resource_id": -1}, "ck_waitlist_entries_resource_id"),
    ({"desired_end": START}, "ck_waitlist_entries_time_order"),
    ({"desired_end": START - timedelta(minutes=1)}, "ck_waitlist_entries_time_order"),
    ({"status": "waiting"}, "ck_waitlist_entries_status"),
    ({"status": "UNKNOWN"}, "ck_waitlist_entries_status"),
])
def test_invalid_entries_rejected(storage, changes, constraint):
    with Session(storage) as session:
        session.add(entry(**changes))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == constraint


@pytest.mark.parametrize("column, value", [
    ("desired_start", "-infinity"), ("desired_end", "infinity"),
])
def test_infinite_intervals_rejected(storage, column, value):
    with storage.begin() as connection:
        with pytest.raises(IntegrityError) as error:
            connection.execute(text(
                "INSERT INTO waitlist_entries (user_id, resource_id, desired_start, desired_end) "
                f"VALUES (7, 11, :start, :end) RETURNING {column}"
            ), {"start": value if column == "desired_start" else START,
                "end": value if column == "desired_end" else END})
        assert error.value.orig.diag.constraint_name == "ck_waitlist_entries_finite_times"


@pytest.mark.parametrize("column", [
    "user_id", "resource_id", "desired_start", "desired_end", "status", "created_at",
])
def test_required_columns_rejected_when_null(storage, column):
    with Session(storage) as session:
        row = entry()
        session.add(row)
        session.flush()
        with pytest.raises(IntegrityError):
            session.execute(text(f"UPDATE waitlist_entries SET {column} = NULL WHERE id = :id"),
                            {"id": row.id})


@pytest.mark.parametrize("first_status", ["WAITING", "OFFERED"])
@pytest.mark.parametrize("second_status", ["WAITING", "OFFERED"])
def test_active_duplicates_rejected_for_equivalent_timezone_instants(
    storage, first_status, second_status
):
    with Session(storage) as session:
        session.add(entry(status=first_status))
        session.flush()
        offset = timezone(timedelta(hours=-6))
        session.add(entry(status=second_status, desired_start=START.astimezone(offset),
                          desired_end=END.astimezone(offset)))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == "uq_waitlist_entries_active_interval"


@pytest.mark.parametrize("status", ["CANCELLED", "CLAIMED", "OFFER_EXPIRED"])
def test_terminal_history_allows_rejoining(storage, status):
    with Session(storage) as session:
        original = entry()
        session.add(original)
        session.flush()
        original.status = status
        session.flush()
        replacement = entry()
        session.add(replacement)
        session.flush()
        assert original.id != replacement.id
        assert session.get(WaitlistEntry, original.id).status == status
        assert list_queue_entries(session, 11, START, END) == [replacement]


def test_reactivating_history_cannot_bypass_active_uniqueness(storage):
    with Session(storage) as session:
        original = entry(status="CANCELLED")
        session.add_all([original, entry()])
        session.flush()
        original.status = "WAITING"
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == "uq_waitlist_entries_active_interval"


def test_uniqueness_is_for_exact_student_resource_and_interval(storage):
    with Session(storage) as session:
        rows = [entry(), entry(user_id=8), entry(resource_id=12),
                entry(desired_start=START + timedelta(minutes=1)),
                entry(desired_end=END + timedelta(minutes=1))]
        session.add_all(rows)
        session.flush()
        assert len({row.id for row in rows}) == 5


def test_queue_uses_exact_interval_and_join_time_then_id(storage):
    with Session(storage) as session:
        joined = datetime(2029, 1, 1, tzinfo=UTC)
        later = entry(user_id=1, created_at=joined + timedelta(seconds=1))
        tied_first = entry(user_id=2, created_at=joined)
        tied_second = entry(user_id=3, status="OFFERED", created_at=joined)
        cancelled = entry(user_id=4, status="CANCELLED", created_at=joined)
        other_queue = entry(user_id=5, desired_end=END + timedelta(minutes=1), created_at=joined)
        other_start = entry(user_id=6, desired_start=START + timedelta(minutes=1))
        other_resource = entry(user_id=7, resource_id=12)
        session.add_all([
            later, tied_first, tied_second, cancelled, other_queue, other_start, other_resource,
        ])
        session.flush()
        assert tied_first.id < tied_second.id
        assert list_queue_entries(session, 11, START, END) == [tied_first, tied_second, later]
        tied_first.status = "CANCELLED"
        session.flush()
        assert list_queue_entries(session, 11, START, END) == [tied_second, later]


def test_concurrent_duplicate_joins_commit_exactly_once(storage):
    barrier = Barrier(2)

    def join():
        with Session(storage) as session:
            # Open both connections before releasing the insert race.
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            barrier.wait(timeout=10)
            session.add(entry())
            try:
                session.commit()
                return "created"
            except IntegrityError as error:
                session.rollback()
                assert error.orig.diag.constraint_name == "uq_waitlist_entries_active_interval"
                return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: join(), range(2)))
    assert sorted(results) == ["created", "duplicate"]
    with Session(storage) as session:
        assert len(list(session.scalars(select(WaitlistEntry)))) == 1


def test_upgrade_is_repeatable_and_downgrade_preserves_other_service_data(storage_database):
    engine, database_url = storage_database
    with Session(engine) as session:
        row = entry(user_id=999)
        session.add(row)
        session.commit()
        entry_id, joined_at = row.id, row.created_at
    migrate(database_url, "upgrade", "head")
    with Session(engine) as session:
        row = session.get(WaitlistEntry, entry_id)
        assert row.user_id == 999 and row.created_at == joined_at
    # Exercise the actual env.py autogenerate filter with unrelated tables present.
    migrate(database_url, "check")
    migrate(database_url, "downgrade", "base")
    with engine.connect() as connection:
        assert "waitlist_entries" not in inspect(connection).get_table_names()
        assert connection.scalar(text(
            "SELECT to_regprocedure('set_waitlist_entries_updated_at()')"
        )) is None
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "backend_revision"
        assert connection.scalar(text("SELECT id FROM backend_sentinel")) == 42
    migrate(database_url, "upgrade", "head")
    with engine.connect() as connection:
        assert "waitlist_entries" in inspect(connection).get_table_names()
