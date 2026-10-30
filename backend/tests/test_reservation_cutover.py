"""The catalog source switch must also prevent legacy booking writes."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.reservations import router
from app.modules.users.models import User


def client_for(session, user):
    app = FastAPI()
    app.include_router(router.reservations_router)
    app.dependency_overrides[get_db] = lambda: session
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def booking_body(resource_id=1):
    start = datetime.now(UTC) + timedelta(days=1)
    return {
        "resourceId": resource_id,
        "startTime": start.isoformat(),
        "endTime": (start + timedelta(hours=1)).isoformat(),
    }


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_service_source_never_calls_legacy_booking(monkeypatch, role):
    monkeypatch.setattr(settings, "catalog_availability_source", "reservation_service")
    create = Mock(side_effect=AssertionError("Legacy booking must not run"))
    monkeypatch.setattr(router, "create_reservation", create)
    session = Mock()
    client = client_for(session, User(id=7, role=role))
    response = client.post("/api/v1/reservations", json=booking_body())
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "RESERVATION_SERVICE_REQUIRED"
    create.assert_not_called()
    assert session.mock_calls == []


@pytest.mark.parametrize("source", ["backend", "reservation_service"])
def test_cutover_preserves_authentication(monkeypatch, source):
    monkeypatch.setattr(settings, "catalog_availability_source", source)
    create = Mock()
    monkeypatch.setattr(router, "create_reservation", create)
    response = client_for(Mock(), None).post("/api/v1/reservations", json=booking_body())
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"
    create.assert_not_called()


def test_cutover_preserves_role_check(monkeypatch):
    monkeypatch.setattr(settings, "catalog_availability_source", "reservation_service")
    create = Mock()
    monkeypatch.setattr(router, "create_reservation", create)
    client = client_for(Mock(), User(id=7, role="unsupported"))
    assert client.post("/api/v1/reservations", json=booking_body()).status_code == 403
    create.assert_not_called()


@pytest.mark.parametrize("source, expected", [("backend", 201), ("reservation_service", 409)])
def test_switch_controls_real_database_writes(
    db, make_user, make_resource, monkeypatch, source, expected,
):
    monkeypatch.setattr(settings, "catalog_availability_source", source)
    user_id, resource_id = make_user(), make_resource()
    with Session(db) as session:
        client = client_for(session, User(id=user_id, role="student"))
        response = client.post("/api/v1/reservations", json=booking_body(resource_id))
    assert response.status_code == expected, response.text
    with db.connect() as connection:
        for table in ("reservations", "resource_allocations"):
            count = connection.scalar(text(
                f"SELECT count(*) FROM {table} WHERE resource_id = :id"
            ), {"id": resource_id})
            assert count == (1 if source == "backend" else 0)
