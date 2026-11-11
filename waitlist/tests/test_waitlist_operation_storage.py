"""Waitlist operation storage against real PostgreSQL in isolated schemas."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import WaitlistEntry, WaitlistOperation
from test_storage import entry, migrate, storage_database  # noqa: F401 (shared fixture)


@pytest.fixture
def operations(storage_database):  # noqa: F811 (pytest fixture dependency)
    engine, _ = storage_database
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_operations, waitlist_entries RESTART IDENTITY"))
    return engine


def operation(**changes):
    operation_id = changes.get("operation_id", uuid4())
    values = dict(
        operation_type="SELECT", operation_id=operation_id,
        request_payload={
            "operationId": str(operation_id), "resourceId": "11",
            "desiredStart": "2030-01-06T14:00:00Z", "desiredEnd": "2030-01-06T15:00:00Z",
            "excludedEntryIds": [],
        },
        response_payload={"operationId": str(operation_id), "entry": None},
        http_status=200, entry_id=None, offer_id=None,
    )
    values.update(changes)
    return WaitlistOperation(**values)


def acknowledgment(**changes):
    operation_id = changes.get("operation_id", uuid4())
    entry_id, offer_id = changes.get("entry_id", 42), changes.get("offer_id", 73)
    values = dict(
        operation_type="ACKNOWLEDGE", operation_id=operation_id,
        entry_id=entry_id, offer_id=offer_id,
        request_payload={
            "operationId": str(operation_id), "entryId": str(entry_id), "offerId": str(offer_id),
        },
        response_payload={
            "operationId": str(operation_id), "entryId": str(entry_id),
            "offerId": str(offer_id), "status": "OFFERED",
        },
    )
    values.update(changes)
    return operation(**values)


def test_migration_matches_operation_model(operations):
    inspector = inspect(operations)
    columns = {column["name"]: column for column in inspector.get_columns("waitlist_operations")}
    assert set(columns) == {
        "operation_type", "operation_id", "request_payload", "response_payload",
        "http_status", "entry_id", "offer_id", "created_at",
    }
    assert {name for name, column in columns.items() if column["nullable"]} == {
        "entry_id", "offer_id",
    }
    assert columns["created_at"]["type"].timezone is True
    assert inspector.get_pk_constraint("waitlist_operations")["constrained_columns"] == [
        "operation_type", "operation_id",
    ]
    assert inspector.get_foreign_keys("waitlist_operations") == []
    indexes = {index["name"]: index for index in inspector.get_indexes("waitlist_operations")}
    assert indexes["uq_waitlist_operations_acknowledged_entry"]["unique"] is True
    assert indexes["uq_waitlist_operations_acknowledged_offer"]["unique"] is True
    checks = {check["name"] for check in inspector.get_check_constraints("waitlist_operations")}
    assert checks == {
        constraint.name for constraint in WaitlistOperation.__table__.constraints
        if constraint.__class__.__name__ == "CheckConstraint"
    }
    with operations.connect() as connection:
        context = MigrationContext.configure(connection, opts={
            "compare_server_default": True,
            "version_table": "waitlist_alembic_version",
            "include_object": lambda obj, name, type_, reflected, compare_to: (
                type_ != "table" or name in Base.metadata.tables
            ),
        })
        assert compare_metadata(context, Base.metadata) == []


@pytest.mark.parametrize("result", ["empty", "candidate", "acknowledged", "conflict"])
def test_results_survive_a_new_database_session(operations, result):
    row = operation()
    if result == "candidate":
        row.entry_id = 42
        row.response_payload["entry"] = {
            "id": "42", "userId": "7", "resourceId": "11",
            "desiredStart": "2030-01-06T14:00:00Z", "desiredEnd": "2030-01-06T15:00:00Z",
        }
    elif result == "acknowledged":
        row = acknowledgment()
    elif result == "conflict":
        row = acknowledgment(http_status=409, response_payload={
            "detail": {"code": "WAITLIST_ENTRY_NOT_ACTIVE", "message": "Entry is no longer active."},
        })
    key = (row.operation_type, row.operation_id)
    expected = (row.request_payload, row.response_payload, row.http_status, row.entry_id, row.offer_id)
    with Session(operations) as session:
        session.add(row)
        session.commit()
    with Session(operations) as session:
        stored = session.get(WaitlistOperation, key)
        assert (
            stored.request_payload, stored.response_payload, stored.http_status,
            stored.entry_id, stored.offer_id,
        ) == expected
        assert stored.created_at.tzinfo is not None


@pytest.mark.parametrize("column", [
    "operation_type", "operation_id", "request_payload", "response_payload",
    "http_status", "created_at",
])
def test_required_operation_columns_reject_sql_null(operations, column):
    with Session(operations) as session:
        row = operation()
        session.add(row)
        session.flush()
        with pytest.raises(IntegrityError):
            session.execute(text(
                f"UPDATE waitlist_operations SET {column} = NULL "
                "WHERE operation_type = :kind AND operation_id = :id"
            ), {"kind": row.operation_type, "id": row.operation_id})


@pytest.mark.parametrize("changes, constraint", [
    ({"operation_type": "UNKNOWN"}, "ck_waitlist_operations_type"),
    ({"http_status": 503}, "ck_waitlist_operations_http_status"),
    ({"request_payload": []}, "ck_waitlist_operations_request_object"),
    ({"request_payload": None}, "ck_waitlist_operations_request_object"),
    ({"response_payload": "success"}, "ck_waitlist_operations_response_object"),
    ({"response_payload": None}, "ck_waitlist_operations_response_object"),
    ({"entry_id": 0}, "ck_waitlist_operations_entry_id"),
    ({"entry_id": -1}, "ck_waitlist_operations_entry_id"),
    ({"operation_type": "ACKNOWLEDGE", "entry_id": 42, "offer_id": 0},
     "ck_waitlist_operations_offer_id"),
    ({"offer_id": 73}, "ck_waitlist_operations_selection_offer"),
    ({"operation_type": "ACKNOWLEDGE", "offer_id": 73},
     "ck_waitlist_operations_acknowledgment_ids"),
    ({"operation_type": "ACKNOWLEDGE", "entry_id": 42},
     "ck_waitlist_operations_acknowledgment_ids"),
])
def test_invalid_operation_records_are_rejected(operations, changes, constraint):
    with Session(operations) as session:
        session.add(operation(**changes))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == constraint


def test_selection_and_acknowledgment_can_share_an_operation_id(operations):
    operation_id = uuid4()
    with Session(operations) as session:
        session.add_all([
            operation(operation_id=operation_id, entry_id=42),
            acknowledgment(operation_id=operation_id),
        ])
        session.commit()
    with Session(operations) as session:
        assert session.get(WaitlistOperation, ("SELECT", operation_id)) is not None
        assert session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)) is not None


@pytest.mark.parametrize("changes", [{}, {"request_payload": {"resourceId": "12"}}])
def test_duplicate_operation_does_not_overwrite_original_result(operations, changes):
    operation_id = uuid4()
    row = operation(operation_id=operation_id)
    original_request, original_response = row.request_payload, row.response_payload
    with Session(operations) as session:
        session.add(row)
        session.commit()
    with Session(operations) as session:
        session.add(operation(operation_id=operation_id, **changes))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == "waitlist_operations_pkey"
        session.rollback()
        stored = session.get(WaitlistOperation, ("SELECT", operation_id))
        assert stored.request_payload == original_request
        assert stored.response_payload == original_response


@pytest.mark.parametrize("changes, constraint", [
    ({"entry_id": 42, "offer_id": 74}, "uq_waitlist_operations_acknowledged_entry"),
    ({"entry_id": 43, "offer_id": 73}, "uq_waitlist_operations_acknowledged_offer"),
])
def test_successful_acknowledgment_bindings_are_unique(operations, changes, constraint):
    with Session(operations) as session:
        session.add(acknowledgment())
        session.flush()
        session.add(acknowledgment(**changes))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == constraint


def test_conflict_records_do_not_consume_successful_acknowledgment_bindings(operations):
    with Session(operations) as session:
        session.add_all([
            acknowledgment(http_status=409, response_payload={
                "detail": {"code": "OPERATION_CONFLICT"},
            }),
            acknowledgment(),
        ])
        session.commit()
    with Session(operations) as session:
        assert sorted(session.scalars(select(WaitlistOperation.http_status))) == [200, 409]


def test_concurrent_duplicate_operations_save_one_result(operations):
    operation_id = uuid4()
    barrier = Barrier(2)

    def save():
        with Session(operations) as session:
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            barrier.wait(timeout=10)
            session.add(operation(operation_id=operation_id))
            try:
                session.commit()
                return "created"
            except IntegrityError as error:
                session.rollback()
                assert error.orig.diag.constraint_name == "waitlist_operations_pkey"
                stored = session.get(WaitlistOperation, ("SELECT", operation_id))
                assert stored.response_payload == {"operationId": str(operation_id), "entry": None}
                return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: save(), range(2)))
    assert sorted(results) == ["created", "duplicate"]
    with Session(operations) as session:
        assert len(list(session.scalars(select(WaitlistOperation)))) == 1


@pytest.mark.parametrize("fail", [False, True])
def test_entry_change_and_operation_result_commit_or_roll_back_together(operations, fail):
    with Session(operations) as session:
        row = entry()
        session.add(row)
        session.commit()
        entry_id = row.id
    operation_id = uuid4()
    with Session(operations) as session:
        row = session.get(WaitlistEntry, entry_id)
        row.status = "OFFERED"
        session.flush()
        session.add(acknowledgment(
            operation_id=operation_id, entry_id=entry_id, offer_id=0 if fail else 73,
        ))
        if fail:
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
        else:
            session.commit()
    with Session(operations) as session:
        assert session.get(WaitlistEntry, entry_id).status == ("WAITING" if fail else "OFFERED")
        assert (session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)) is None) == fail


def test_operation_migration_preserves_entries_and_backend_data(operations, storage_database):  # noqa: F811
    engine, database_url = storage_database
    migrate(database_url, "downgrade", "0001_waitlist_storage")
    with Session(engine) as session:
        session.add_all([entry(user_id=user, status=status) for user, status in [
            (1, "WAITING"), (2, "OFFERED"), (3, "CANCELLED"),
        ]])
        session.commit()
    with engine.connect() as connection:
        before = list(connection.execute(select(WaitlistEntry.__table__).order_by(WaitlistEntry.id)))
    migrate(database_url, "upgrade", "head")
    operation_id = uuid4()
    created_at = datetime(2026, 11, 11, tzinfo=UTC)
    with Session(engine) as session:
        session.add(operation(operation_id=operation_id, created_at=created_at))
        session.commit()
    migrate(database_url, "upgrade", "head")
    migrate(database_url, "check")
    with Session(engine) as session:
        saved = session.get(WaitlistOperation, ("SELECT", operation_id))
        assert saved.created_at == created_at
        assert saved.response_payload == {"operationId": str(operation_id), "entry": None}
    migrate(database_url, "downgrade", "0001_waitlist_storage")
    with engine.connect() as connection:
        assert "waitlist_operations" not in inspect(connection).get_table_names()
        assert list(connection.execute(
            select(WaitlistEntry.__table__).order_by(WaitlistEntry.id),
        )) == before
        assert connection.scalar(text("SELECT version_num FROM waitlist_alembic_version")) == (
            "0001_waitlist_storage"
        )
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "backend_revision"
        assert connection.scalar(text("SELECT id FROM backend_sentinel")) == 42
    migrate(database_url, "upgrade", "head")
    with engine.connect() as connection:
        assert list(connection.execute(
            select(WaitlistEntry.__table__).order_by(WaitlistEntry.id),
        )) == before
        assert connection.scalar(text("SELECT count(*) FROM waitlist_operations")) == 0
