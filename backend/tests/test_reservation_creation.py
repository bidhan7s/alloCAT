"""SCRUM-39: booking creation rules and endpoint behavior (specs/reservation-rules.md)."""

import os
import subprocess
import sys
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth.dependencies import Role, get_current_user
from app.modules.reservations.router import reservations_router
from app.modules.reservations.schemas import ReservationCreateBody
from app.modules.reservations.service import create_reservation
from app.modules.users.models import User

ROOT = Path(__file__).resolve().parents[2]

START = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
END = START + timedelta(hours=1)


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
    schema = f"test_booking_{uuid4().hex}"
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


def _user_id(db: Engine) -> int:
    with db.begin() as conn:
        return conn.execute(
            text("INSERT INTO users (email, password_hash, name) "
                 "VALUES (:email, 'test-hash', 'Test User') RETURNING id"),
            {"email": f"booker-{uuid4().hex}@example.com"},
        ).scalar_one()


def _resource_id(db: Engine, status: str = "ACTIVE") -> int:
    with db.begin() as conn:
        return conn.execute(
            text("INSERT INTO resources (category, kind, name, location, capacity, status) "
                 "VALUES ('study', 'ROOM', :name, 'Library', 4, :status) RETURNING id"),
            {"name": f"Room {uuid4().hex[:8]}", "status": status},
        ).scalar_one()


def _body(resource_id: int, **overrides) -> ReservationCreateBody:
    params = {"start_time": START, "end_time": END, **overrides}
    return ReservationCreateBody(resourceId=resource_id, **params)


def _book(db: Engine, resource_id: int, **overrides) -> dict[str, str]:
    with Session(db) as session:
        return create_reservation(session, _user_id(db), _body(resource_id, **overrides))


def test_valid_booking_confirmed(db: Engine) -> None:
    result = _book(db, _resource_id(db))
    assert result["status"] == "CONFIRMED"
    with db.connect() as conn:
        # The DB trigger derives the 15-minute check-in deadline for rooms.
        assert conn.scalar(
            text("SELECT checkin_deadline = :expected FROM reservations WHERE id = :id"),
            {"expected": START + timedelta(minutes=15), "id": int(result["id"])},
        ) is True


def test_unknown_resource_rejected(db: Engine) -> None:
    with pytest.raises(HTTPException, match="RESOURCE_NOT_FOUND"):
        _book(db, 9_999_999)


def test_inactive_resource_rejected(db: Engine) -> None:
    with pytest.raises(HTTPException, match="RESOURCE_UNAVAILABLE"):
        _book(db, _resource_id(db, status="MAINTENANCE"))


def test_naive_time_rejected(db: Engine) -> None:
    with pytest.raises(HTTPException, match="INVALID_TIME_RANGE"):
        _book(db, _resource_id(db), start_time=START.replace(tzinfo=None))


def test_backwards_or_past_range_rejected(db: Engine) -> None:
    resource_id = _resource_id(db)
    with pytest.raises(HTTPException, match="INVALID_TIME_RANGE"):
        _book(db, resource_id, start_time=END, end_time=START)
    with pytest.raises(HTTPException, match="INVALID_TIME_RANGE"):
        _book(db, resource_id,
              start_time=START - timedelta(days=7), end_time=START - timedelta(days=7) + timedelta(hours=1))


def test_duration_limits_enforced(db: Engine) -> None:
    resource_id = _resource_id(db)
    with pytest.raises(HTTPException, match="DURATION_OUT_OF_RANGE"):
        _book(db, resource_id, end_time=START + timedelta(minutes=10))
    with pytest.raises(HTTPException, match="DURATION_OUT_OF_RANGE"):
        _book(db, resource_id, end_time=START + timedelta(hours=5))


def test_too_far_ahead_rejected(db: Engine) -> None:
    with pytest.raises(HTTPException, match="OUTSIDE_BOOKING_WINDOW"):
        _book(db, _resource_id(db),
              start_time=START + timedelta(days=30), end_time=START + timedelta(days=30, hours=1))


def test_overlap_conflict_details(db: Engine) -> None:
    resource_id = _resource_id(db)
    _book(db, resource_id)
    with pytest.raises(HTTPException, match="RESERVATION_CONFLICT") as err:
        _book(db, resource_id,
              start_time=START + timedelta(minutes=30), end_time=END + timedelta(minutes=30))
    assert err.value.detail["details"]["conflictingStart"] == START.isoformat()


def test_adjacent_and_other_resource_allowed(db: Engine) -> None:
    resource_id = _resource_id(db)
    _book(db, resource_id)
    _book(db, resource_id, start_time=END, end_time=END + timedelta(hours=1))
    _book(db, _resource_id(db))  # same slot, different resource


def test_concurrent_overlap_one_winner(db: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both availability checks pass before either insert commits, so the race is
    decided by the exclusion constraint — that IntegrityError-to-409 path is what
    this test guards. Without the barrier, a fast winner lets the loser exit at the
    pre-check and never exercises it."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy.exc import IntegrityError

    from app.modules.reservations import service as reservations_service

    resource_id = _resource_id(db)
    barrier = Barrier(2)
    real_lookup = reservations_service._blocking_booking
    prechecks = 0

    def synchronized_lookup(*args, **kwargs):
        nonlocal prechecks
        result = real_lookup(*args, **kwargs)
        prechecks += 1
        if prechecks <= 2:  # the two initial availability pre-checks
            assert result is None  # both observed the slot as free
            barrier.wait(timeout=10)  # release both into the insert race
        # the loser's refetch after rollback skips the barrier
        return result

    monkeypatch.setattr(reservations_service, "_blocking_booking", synchronized_lookup)

    def attempt() -> str:
        try:
            with Session(db) as session:
                create_reservation(session, _user_id(db), _body(resource_id))
            return "booked"
        except HTTPException as exc:
            assert exc.detail["code"] == "RESERVATION_CONFLICT"
            assert isinstance(exc.__cause__, IntegrityError)
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(lambda _: attempt(), range(2))) == ["booked", "conflict"]

    with db.connect() as conn:
        # The loser's rollback leaves no orphan reservation row.
        assert conn.scalar(
            text("SELECT count(*) FROM reservations WHERE resource_id = :rid"),
            {"rid": resource_id},
        ) == 1
        assert conn.scalar(
            text("SELECT count(*) FROM resource_allocations WHERE resource_id = :rid"),
            {"rid": resource_id},
        ) == 1


def _app(db: Engine, user: User | None) -> FastAPI:
    app = FastAPI()
    app.include_router(reservations_router)
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user

    def override_db() -> Generator[Session]:
        with Session(db) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return app


def test_endpoint_201_and_owner_is_token_user(db: Engine) -> None:
    user = User(id=_user_id(db), role=Role.STUDENT)
    client = TestClient(_app(db, user))
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": _resource_id(db), "startTime": START.isoformat(),
              "endTime": END.isoformat()},
    )
    assert response.status_code == 201
    assert response.json()["userId"] == str(user.id)


def test_endpoint_rejects_owner_field_in_body(db: Engine) -> None:
    client = TestClient(_app(db, User(id=_user_id(db), role=Role.STUDENT)))
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": _resource_id(db), "startTime": START.isoformat(),
              "endTime": END.isoformat(), "userId": 1},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"


def test_endpoint_rejects_malformed_input(db: Engine) -> None:
    """Coerced ids and non-ISO timestamps are 422s, never bookings or 500s."""
    resource_id = _resource_id(db)
    client = TestClient(_app(db, User(id=_user_id(db), role=Role.STUDENT)))
    start_iso, end_iso = START.isoformat(), END.isoformat()
    payloads = [
        {"resourceId": True, "startTime": start_iso, "endTime": end_iso},
        {"resourceId": 1.5, "startTime": start_iso, "endTime": end_iso},
        {"resourceId": "123", "startTime": start_iso, "endTime": end_iso},
        # One above PostgreSQL's bigint max: must be 422, not 500
        {"resourceId": 9223372036854775808, "startTime": start_iso, "endTime": end_iso},
        {"resourceId": resource_id, "startTime": int(START.timestamp()), "endTime": end_iso},
        {"resourceId": resource_id, "startTime": start_iso, "endTime": int(END.timestamp())},
        # Numeric strings are not ISO 8601 either (Pydantic would coerce these)
        {"resourceId": resource_id, "startTime": "1790469641", "endTime": end_iso},
        {"resourceId": resource_id, "startTime": start_iso, "endTime": "1790473241"},
    ]
    for payload in payloads:
        response = client.post("/api/v1/reservations", json=payload)
        assert response.status_code == 422, payload
        assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
    with db.connect() as conn:
        assert conn.scalar(
            text("SELECT count(*) FROM reservations WHERE resource_id = :rid"),
            {"rid": resource_id},
        ) == 0


def test_openapi_documents_created_reservation(db: Engine) -> None:
    client = TestClient(_app(db, None))
    spec = client.get("/openapi.json").json()
    created = spec["paths"]["/api/v1/reservations"]["post"]["responses"]["201"]
    assert created["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ReservationCreated"
    }
    fields = spec["components"]["schemas"]["ReservationCreated"]["properties"]
    assert set(fields) == {
        "id", "userId", "resourceId", "startTime", "endTime", "status", "createdAt"
    }


def test_endpoint_requires_authentication(db: Engine) -> None:
    client = TestClient(_app(db, None))
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": _resource_id(db), "startTime": START.isoformat(),
              "endTime": END.isoformat()},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"
