"""SCRUM-38: prove the reservation schema at the database level.

Runs the combined migrations in an isolated schema. SCRUM-13 provides real
users; resources remains a test-only stub until SCRUM-56 supplies its table.
"""

import os
import subprocess
import sys
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import BigInteger, Column, Connection, Engine, Table, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import Base
from app.modules.users.models import User  # noqa: F401  (register real users table)

# Stub only the missing SCRUM-56 FK target for ORM dependency ordering.
Table(
    "resources", Base.metadata, Column("id", BigInteger, primary_key=True), extend_existing=True
)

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
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE resources "
                              "(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY)"))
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
    resource_id = conn.execute(
        text("INSERT INTO resources DEFAULT VALUES RETURNING id")
    ).scalar_one()
    return user_id, resource_id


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


def test_overlapping_allocation_rejected(db: Engine) -> None:
    with db.begin() as conn:
        user_id, resource_id = _parent_ids(conn)
        rid1 = _reserve(conn, user_id, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00")
        rid2 = _reserve(conn, user_id, resource_id, "2030-02-01 10:30+00", "2030-02-01 11:30+00")
        _allocate(conn, resource_id, "2030-02-01 10:00+00", "2030-02-01 11:00+00", rid1)

    with pytest.raises(IntegrityError, match="ex_resource_allocations_no_overlap"):
        with db.begin() as conn:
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
        other_resource = conn.execute(
            text("INSERT INTO resources DEFAULT VALUES RETURNING id")
        ).scalar_one()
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
