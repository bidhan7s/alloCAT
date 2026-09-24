"""SCRUM-38: prove the reservation schema at the database level.

Runs the combined user, resource, and reservation migrations in an isolated schema.
"""

import os
import subprocess
import sys
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.users.models import User  # noqa: F401  (register real users table)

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
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL migration checks")
    schema = f"test_reservations_{uuid4().hex}"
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


def _parent_ids(conn: Connection) -> tuple[int, int]:
    user_id = conn.execute(
        text("INSERT INTO users (email, password_hash, name) "
             "VALUES (:email, 'test-hash', 'Test User') RETURNING id"),
        {"email": f"test-{uuid4().hex}@example.com"},
    ).scalar_one()
    resource_id = _resource_id(conn)
    return user_id, resource_id


def _resource_id(conn: Connection) -> int:
    return conn.execute(
        text("INSERT INTO resources (category, kind, name, location, capacity) "
             "VALUES ('study', 'ROOM', 'Study room', 'Library', 4) RETURNING id"),
    ).scalar_one()


def _reserve(conn: Connection, user_id: int, resource_id: int, start: str, end: str) -> int:
    return conn.execute(
        text(
            "INSERT INTO reservations (user_id, resource_id, start_time, end_time)"
            " VALUES (:u, :r, :s, :e) RETURNING id"
        ),
        {"u": user_id, "r": resource_id, "s": start, "e": end},
    ).scalar_one()


def _allocate(
    conn: Connection,
    resource_id: int,
    start: str,
    end: str,
    reservation_id: int | None,
    released: bool = False,
) -> None:
    conn.execute(
        text(
            "INSERT INTO resource_allocations"
            " (resource_id, start_time, end_time, reservation_id, released_at)"
            " VALUES (:rid, :s, :e, :res, CASE WHEN :rel THEN now() ELSE NULL END)"
        ),
        {"rid": resource_id, "s": start, "e": end, "res": reservation_id, "rel": released},
    )


def test_tables_constraints_and_extension_created(db: Engine) -> None:
    with db.connect() as conn:
        names = conn.execute(
            text("SELECT conname FROM pg_constraint ORDER BY 1")
        ).scalars().all()
    assert "ex_resource_allocations_no_overlap" in names
    assert "ck_reservations_time_order" in names
    assert "ck_reservations_status" in names
    assert "ck_resource_allocations_time_order" in names
    assert "ck_resource_allocations_one_owner" in names


def test_orm_roundtrip_defaults(db: Engine) -> None:
    from app.models import Reservation, ResourceAllocation

    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
    start = datetime(2030, 1, 6, 10, tzinfo=timezone.utc)
    end = datetime(2030, 1, 6, 11, tzinfo=timezone.utc)

    with Session(db) as session:
        reservation = Reservation(user_id=user_id, resource_id=resource_id,
                                  start_time=start, end_time=end)
        reservation.allocation = ResourceAllocation(
            resource_id=resource_id, start_time=start, end_time=end
        )
        session.add(reservation)
        session.commit()
        session.refresh(reservation)

        assert reservation.id is not None
        assert reservation.status == "CONFIRMED"
        assert reservation.created_at is not None
        assert reservation.allocation is not None
        assert reservation.allocation.reservation_id == reservation.id
        assert reservation.checkin_deadline == datetime(2030, 1, 6, 10, 15, tzinfo=timezone.utc)


def test_overlapping_allocation_rejected(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid1 = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        _allocate(conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid1)

    with pytest.raises(IntegrityError, match="ex_resource_allocations_no_overlap"):
        with db.begin() as conn:
            rid2 = _reserve(conn, user_id, resource_id,
                            "2030-02-01 10:30+00", "2030-02-01 11:30+00")
            _allocate(conn, resource_id, "2030-02-01 10:30+00", "2030-02-01 11:30+00", rid2)


def test_adjacent_intervals_allowed(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid1 = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        rid2 = _reserve(conn, user_id, resource_id, "2030-02-01 11:00+00", "2030-02-01 12:00+00")
        _allocate(conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid1)
        # touches the previous interval at its boundary — half-open [start, end)
        _allocate(conn, resource_id, "2030-02-01 11:00+00", "2030-02-01 12:00+00", rid2)


def test_overlap_on_different_resource_allowed(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        other_resource = _resource_id(conn)
        rid1 = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        rid2 = _reserve(conn, user_id, other_resource, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        _allocate(conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid1)
        _allocate(conn, other_resource, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid2)


def test_released_allocation_stops_blocking(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid1 = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        rid2 = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        _allocate(
            conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid1, released=True
        )
        conn.execute(text("UPDATE reservations SET status = 'CANCELLED', cancelled_at = now(), "
                          "released_at = now() WHERE id = :id"), {"id": rid1})
        _allocate(conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid2)


def test_end_before_start_rejected(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)

    with pytest.raises(IntegrityError, match="ck_reservations_time_order"):
        with db.begin() as conn:
            _reserve(conn, user_id, resource_id, "2030-02-01 11:00+00", "2030-02-01 10:00+00")


def test_allocation_requires_exactly_one_owner(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        _allocate(conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid)

    with pytest.raises(IntegrityError, match="ck_resource_allocations_one_owner"):
        with db.begin() as conn:
            conn.execute(  # neither owner set
                text(
                    "INSERT INTO resource_allocations (resource_id, start_time, end_time)"
                    " VALUES (:r, '2030-02-01 10:00+00', '2030-02-01 11:00+00')"
                ),
                {"r": resource_id},
            )
    with pytest.raises(IntegrityError, match="ck_resource_allocations_one_owner"):
        with db.begin() as conn:
            conn.execute(  # both owners set
                text(
                    "INSERT INTO resource_allocations"
                    " (resource_id, start_time, end_time, reservation_id, offer_id)"
                    " VALUES (:r, '2030-02-01 10:00+00', '2030-02-01 11:00+00', :rid, 1)"
                ),
                {"r": resource_id, "rid": rid},
            )


def test_downgrade_returns_to_baseline(db: Engine) -> None:
    _alembic(db.url.render_as_string(hide_password=False), "downgrade", "base")
    with db.connect() as conn:
        tables = conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
        ).scalars().all()
    assert "reservations" not in tables
    assert "resource_allocations" not in tables
    assert "users" not in tables
    assert "resources" not in tables
    _alembic(db.url.render_as_string(hide_password=False), "upgrade", "head")


@pytest.mark.parametrize("start,end", [
    ("-infinity", "2030-02-01 11:00+00"),
    ("2030-02-01 10:00+00", "infinity"),
])
def test_infinite_reservation_times_rejected(db, start, end):
    with pytest.raises(IntegrityError, match="ck_reservations_finite_times"):
        with db.begin() as conn:
            user_id, resource_id = _parent_ids(conn)
            _reserve(conn, user_id, resource_id, start, end)


@pytest.mark.parametrize("mismatch", ["resource", "start", "end"])
def test_allocation_must_match_reservation(db, mismatch):
    with pytest.raises(IntegrityError, match="fk_resource_allocations_reservation"):
        with db.begin() as conn:
            user_id, resource_id = _parent_ids(conn)
            rid = _reserve(conn, user_id, resource_id, "2031-02-01 10:00+00", "2031-02-01 11:00+00")
            _allocate(conn, _resource_id(conn) if mismatch == "resource" else resource_id,
                      "2031-02-01 10:30+00" if mismatch == "start" else "2031-02-01 10:00+00",
                      "2031-02-01 11:30+00" if mismatch == "end" else "2031-02-01 11:00+00", rid)


@pytest.mark.parametrize("status", ["CONFIRMED", "AWAITING_CHECKIN", "ACTIVE"])
def test_live_reservation_requires_allocation_at_commit(db, status):
    with pytest.raises(IntegrityError, match="invalid allocation state"):
        with db.begin() as conn:
            user_id, resource_id = _parent_ids(conn)
            rid = _reserve(conn, user_id, resource_id, "2031-03-01 10:00+00", "2031-03-01 11:00+00")
            conn.execute(text("UPDATE reservations SET status = :status WHERE id = :id"),
                         {"status": status, "id": rid})


@pytest.mark.parametrize("operation", [
    "DELETE FROM resource_allocations WHERE reservation_id = :id",
    "UPDATE resource_allocations SET released_at = now() WHERE reservation_id = :id",
    "UPDATE reservations SET status = 'CANCELLED', cancelled_at = now() WHERE id = :id",
])
def test_inconsistent_release_or_cancellation_rejected_at_commit(db, operation):
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid = _reserve(conn, user_id, resource_id, "2031-04-01 10:00+00", "2031-04-01 11:00+00")
        _allocate(conn, resource_id, "2031-04-01 10:00+00", "2031-04-01 11:00+00", rid)
    with pytest.raises(IntegrityError, match="invalid allocation state"):
        with db.begin() as conn:
            conn.execute(text(operation), {"id": rid})


@pytest.mark.parametrize("status,column", [("CANCELLED", "cancelled_at"),
                                           ("NO_SHOW", "no_show_at"),
                                           ("COMPLETED", "completed_at")])
def test_terminal_status_requires_timestamp(db, status, column):
    with pytest.raises(IntegrityError, match=f"ck_reservations_{column}"):
        with db.begin() as conn:
            user_id, resource_id = _parent_ids(conn)
            rid = _reserve(conn, user_id, resource_id, "2031-05-01 10:00+00", "2031-05-01 11:00+00")
            conn.execute(text("UPDATE reservations SET status = :status WHERE id = :id"),
                         {"status": status, "id": rid})


def test_room_deadline_and_no_show_preserved(db):
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid = _reserve(conn, user_id, resource_id, "2031-06-01 10:00+00", "2031-06-01 11:00+00")
        _allocate(conn, resource_id, "2031-06-01 10:00+00", "2031-06-01 11:00+00", rid)
        assert conn.scalar(text("SELECT checkin_deadline = start_time + interval '15 minutes' "
                                "FROM reservations WHERE id = :id"), {"id": rid})
    with db.begin() as conn:
        conn.execute(text("UPDATE reservations SET status = 'NO_SHOW', no_show_at = now(), "
                          "released_at = now() WHERE id = :id"), {"id": rid})
        conn.execute(text("UPDATE resource_allocations SET released_at = now() "
                          "WHERE reservation_id = :id"), {"id": rid})
    with db.begin() as conn:
        conn.execute(text("UPDATE reservations SET status = 'EXPIRED' WHERE id = :id"), {"id": rid})
    with pytest.raises(IntegrityError, match="no_show_at must be preserved"):
        with db.begin() as conn:
            conn.execute(text("UPDATE reservations SET no_show_at = NULL WHERE id = :id"), {"id": rid})


def test_reassignment_checks_old_reservation(db):
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        original = _reserve(conn, user_id, resource_id,
                            "2031-07-01 10:00+00", "2031-07-01 11:00+00")
        _allocate(conn, resource_id, "2031-07-01 10:00+00", "2031-07-01 11:00+00", original)
    with pytest.raises(IntegrityError, match="invalid allocation state"):
        with db.begin() as conn:
            replacement = _reserve(conn, user_id, resource_id,
                                   "2031-07-01 10:00+00", "2031-07-01 11:00+00")
            conn.execute(text("UPDATE resource_allocations SET reservation_id = :new "
                              "WHERE reservation_id = :old"), {"new": replacement, "old": original})


def test_all_models_match_migrations(db):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import inspect
    from app.core.db import Base
    import app.models  # noqa: F401

    with db.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_server_default": True})
        assert compare_metadata(context, Base.metadata) == []
        for name in ("resources", "reservations", "resource_allocations", "users"):
            identity = next(column for column in inspect(conn).get_columns(name)
                            if column["name"] == "id")
            assert identity["identity"]["always"] is True


def test_concurrent_booking_has_one_winner(db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
    barrier = Barrier(2)

    def book():
        try:
            with db.begin() as conn:
                conn.execute(text("SET LOCAL statement_timeout = '10s'"))
                rid = _reserve(conn, user_id, resource_id,
                               "2032-01-01 10:00+00", "2032-01-01 11:00+00")
                barrier.wait(timeout=10)
                _allocate(conn, resource_id, "2032-01-01 10:00+00", "2032-01-01 11:00+00", rid)
            return "booked"
        except IntegrityError as error:
            assert error.orig.diag.constraint_name == "ex_resource_allocations_no_overlap"
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: book(), range(2)))
    assert sorted(results) == ["booked", "conflict"]
    with db.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM reservations WHERE resource_id = :id"),
                           {"id": resource_id}) == 1


@pytest.mark.parametrize("start,end", [("-infinity", "2030-02-01 11:00+00"),
                                       ("2030-02-01 10:00+00", "infinity")])
def test_infinite_allocation_times_rejected(db, start, end):
    with pytest.raises(IntegrityError, match="ck_resource_allocations_finite_times"):
        with db.begin() as conn:
            user_id, resource_id = _parent_ids(conn)
            rid = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
            _allocate(conn, resource_id, start, end, rid)


def test_equipment_has_no_assumed_checkin_deadline(db):
    with db.begin() as conn:
        user_id, _ = _parent_ids(conn)
        resource_id = conn.scalar(text(
            "INSERT INTO resources (name, kind, category, equipment_type, location) "
            "VALUES ('Camera', 'EQUIPMENT', 'cameras', 'camera', 'Desk') RETURNING id"
        ))
        rid = _reserve(conn, user_id, resource_id, "2032-02-01 10:00+00", "2032-02-01 11:00+00")
        _allocate(conn, resource_id, "2032-02-01 10:00+00", "2032-02-01 11:00+00", rid)
        assert conn.scalar(text("SELECT checkin_deadline FROM reservations WHERE id = :id"),
                           {"id": rid}) is None
