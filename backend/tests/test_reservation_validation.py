"""SCRUM-41: validation order, boundary values, and the HTTP error contract for
booking creation (specs/reservation-rules.md; covers: AC-2, AC-5, AC-6, AC-7).

Rule checks must fail in the spec's fixed order so the form always gets the same
error for the same broken request. Happy paths, far-from-boundary rejections, and
concurrency already live in test_reservation_creation.py / test_reservation_model.py.
"""

from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth.dependencies import Role, get_current_user
from app.modules.reservations.router import reservations_router
from app.modules.reservations.schemas import ReservationCreateBody
from app.modules.reservations.service import create_reservation
from app.modules.users.models import User

START = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
END = START + timedelta(hours=1)


def _book(db: Engine, user_id: int, resource_id: int, **overrides: datetime) -> dict[str, str]:
    params = {"start_time": START, "end_time": END, **overrides}
    body = ReservationCreateBody(resourceId=resource_id, **params)
    with Session(db) as session:
        return create_reservation(session, user_id, body)


def test_missing_resource_beats_invalid_times(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """404 outranks every time error (spec order: resource check before time checks)."""
    with pytest.raises(HTTPException) as err:
        _book(db, make_user(), 9_999_999, start_time=END, end_time=START)
    assert err.value.status_code == 404
    assert err.value.detail["code"] == "RESOURCE_NOT_FOUND"


def test_inactive_resource_beats_invalid_times(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """409 RESOURCE_UNAVAILABLE outranks the time errors (spec order 3 before 4)."""
    past = START - timedelta(days=2)
    with pytest.raises(HTTPException) as err:
        _book(db, make_user(), make_resource(status="MAINTENANCE"),
              start_time=past, end_time=past + timedelta(hours=1))
    assert err.value.status_code == 409
    assert err.value.detail["code"] == "RESOURCE_UNAVAILABLE"


def test_time_range_beats_duration(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """INVALID_TIME_RANGE outranks DURATION_OUT_OF_RANGE (spec order 4 before 5)."""
    user_id, resource_id = make_user(), make_resource()
    with pytest.raises(HTTPException) as naive:
        _book(db, user_id, resource_id,
              start_time=(START.replace(tzinfo=None)), end_time=END.replace(tzinfo=None))
    assert naive.value.detail["code"] == "INVALID_TIME_RANGE"
    past = datetime.now(UTC) - timedelta(hours=2)
    with pytest.raises(HTTPException) as too_early:
        _book(db, user_id, resource_id, start_time=past, end_time=past + timedelta(hours=5))
    assert too_early.value.detail["code"] == "INVALID_TIME_RANGE"


def test_duration_beats_booking_window(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """DURATION_OUT_OF_RANGE outranks OUTSIDE_BOOKING_WINDOW (spec order 5 before 6)."""
    far = datetime.now(UTC) + timedelta(days=30)
    with pytest.raises(HTTPException) as err:
        _book(db, make_user(), make_resource(),
              start_time=far, end_time=far + timedelta(hours=5))
    assert err.value.detail["code"] == "DURATION_OUT_OF_RANGE"


def test_duration_boundaries(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """Exactly 15 and exactly 120 minutes book; one minute outside either fails (AC-5)."""
    user_id = make_user()
    for minutes in (14, 121):
        with pytest.raises(HTTPException) as err:
            _book(db, user_id, make_resource(), end_time=START + timedelta(minutes=minutes))
        assert err.value.status_code == 422
        assert err.value.detail["code"] == "DURATION_OUT_OF_RANGE"
    for minutes in (15, 120):
        booked = _book(db, user_id, make_resource(), end_time=START + timedelta(minutes=minutes))
        assert booked["status"] == "CONFIRMED"


def test_advance_window_boundary(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """Exactly 7 days ahead books; half an hour beyond is rejected (AC-6)."""
    now = datetime.now(UTC).replace(microsecond=0)
    booked = _book(db, make_user(), make_resource(),
                   start_time=now + timedelta(days=7), end_time=now + timedelta(days=7, hours=1))
    assert booked["status"] == "CONFIRMED"
    with pytest.raises(HTTPException) as err:
        _book(db, make_user(), make_resource(),
              start_time=now + timedelta(days=7, minutes=30),
              end_time=now + timedelta(days=7, hours=1, minutes=30))
    assert err.value.status_code == 422
    assert err.value.detail["code"] == "OUTSIDE_BOOKING_WINDOW"


def _client(db: Engine, user_id: int) -> TestClient:
    app = FastAPI()
    app.include_router(reservations_router)
    app.dependency_overrides[get_current_user] = lambda: User(id=user_id, role=Role.STUDENT)

    def override_db() -> Generator[Session]:
        with Session(db) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return TestClient(app)


def test_conflict_shape_over_http(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """The 409 body carries the blocking slot for the form (spec API table, AC-7)."""
    resource_id = make_resource()
    _book(db, make_user(), resource_id)
    client = _client(db, make_user())
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": resource_id,
              "startTime": (START + timedelta(minutes=30)).isoformat(),
              "endTime": (END + timedelta(minutes=30)).isoformat()},
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "RESERVATION_CONFLICT"
    assert detail["fieldErrors"] == []
    assert detail["details"] == {
        "conflictingStart": START.isoformat(),
        "conflictingEnd": END.isoformat(),
    }


def test_rule_error_envelope_over_http(
    db: Engine, make_user: Callable[[], int], make_resource: Callable[..., int]
) -> None:
    """Rule 422s share the auth envelope and stay distinct from VALIDATION_ERROR."""
    client = _client(db, make_user())
    past = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": make_resource(),
              "startTime": past.isoformat(), "endTime": (past + timedelta(hours=1)).isoformat()},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "INVALID_TIME_RANGE"
    assert detail["fieldErrors"] == []
