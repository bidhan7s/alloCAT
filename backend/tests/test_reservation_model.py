"""SCRUM-38: prove the reservation schema at the database level.

Runs the real Alembic migration against a scratch database on the local
docker-compose Postgres. users/resources tables are minimal stubs standing in
for SCRUM-13 / SCRUM-56, which own the real definitions.
"""

import os
import subprocess
import sys
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import BigInteger, Column, Connection, Engine, Table, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import Base

# Stub FK targets so ORM dependency ordering can resolve them in tests.
Table(
    "users", Base.metadata, Column("id", BigInteger, primary_key=True), extend_existing=True
)
Table(
    "resources", Base.metadata, Column("id", BigInteger, primary_key=True), extend_existing=True
)

ROOT = Path(__file__).resolve().parents[2]
PG_BASE = "postgresql+psycopg://allocat:allocat_dev_only@localhost:5432"
TEST_DB = "allocat_scrum38_test"
TEST_URL = f"{PG_BASE}/{TEST_DB}"


def _alembic(*args: str) -> None:
    env = {**os.environ, "DATABASE_URL": TEST_URL}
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
    admin = create_engine(f"{PG_BASE}/allocat", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    admin.dispose()

    engine = create_engine(TEST_URL)
    with engine.begin() as conn:  # stub parents for this migration's FKs
        conn.execute(
            text("CREATE TABLE users (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY)")
        )
        conn.execute(
            text("CREATE TABLE resources (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY)")
        )
    _alembic("upgrade", "head")
    yield engine
    engine.dispose()

    admin = create_engine(f"{PG_BASE}/allocat", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
    admin.dispose()


def _parent_ids(conn: Connection) -> tuple[int, int]:
    user_id = conn.execute(text("INSERT INTO users DEFAULT VALUES RETURNING id")).scalar_one()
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
    _alembic("downgrade", "base")
    with db.connect() as conn:
        tables = conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars().all()
    assert "reservations" not in tables
    assert "resource_allocations" not in tables
