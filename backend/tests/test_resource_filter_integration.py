"""SCRUM-22 availability checks against migrated PostgreSQL tables."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.main import app
from app.modules.auth.dependencies import get_current_user
from test_reservation_model import db as migrated_db  # noqa: F401


def test_availability_respects_overlapping_adjacent_and_released_allocations(
    migrated_db: Engine,  # noqa: F811  (pytest injects the imported fixture)
) -> None:
    booked_start = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )
    booked_end = booked_start + timedelta(hours=1)

    with migrated_db.begin() as connection:
        user_id = connection.execute(
            text(
                "INSERT INTO users (email, password_hash, name) "
                "VALUES (:email, 'test-hash', 'Search Student') RETURNING id"
            ),
            {"email": f"search-{uuid4().hex}@example.com"},
        ).scalar_one()
        blocked_id = connection.execute(
            text(
                "INSERT INTO resources "
                "(name, kind, category, location, capacity, features) "
                "VALUES ('Booked room', 'ROOM', 'scrum22_study', 'Library', 6, "
                "ARRAY['whiteboard']::text[]) RETURNING id"
            )
        ).scalar_one()
        free_id = connection.execute(
            text(
                "INSERT INTO resources "
                "(name, kind, category, location, capacity, features) "
                "VALUES ('Free room', 'ROOM', 'scrum22_study', 'Library', 4, "
                "ARRAY['whiteboard']::text[]) RETURNING id"
            )
        ).scalar_one()
        reservation_id = connection.execute(
            text(
                "INSERT INTO reservations (user_id, resource_id, start_time, end_time) "
                "VALUES (:user_id, :resource_id, :start_time, :end_time) RETURNING id"
            ),
            {
                "user_id": user_id, "resource_id": blocked_id,
                "start_time": booked_start, "end_time": booked_end,
            },
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO resource_allocations "
                "(resource_id, start_time, end_time, reservation_id) "
                "VALUES (:resource_id, :start_time, :end_time, :reservation_id)"
            ),
            {
                "resource_id": blocked_id, "start_time": booked_start,
                "end_time": booked_end, "reservation_id": reservation_id,
            },
        )

    with Session(migrated_db) as session:
        app.dependency_overrides[get_db] = lambda: session
        app.dependency_overrides[get_current_user] = lambda: object()
        try:
            with TestClient(app) as client:
                def availability(start: datetime, end: datetime, available_only: bool):
                    return client.get(
                        "/api/v1/resources/availability",
                        params={
                            "category": "scrum22_study",
                            "startTime": start.isoformat(),
                            "endTime": end.isoformat(),
                            "availableOnly": str(available_only).lower(),
                        },
                    )

                overlap = availability(
                    booked_start + timedelta(minutes=30),
                    booked_end + timedelta(minutes=30),
                    False,
                )
                assert overlap.status_code == 200
                assert {
                    item["id"]: item["isAvailable"] for item in overlap.json()["items"]
                } == {str(free_id): True, str(blocked_id): False}

                available = availability(
                    booked_start + timedelta(minutes=30),
                    booked_end + timedelta(minutes=30),
                    True,
                )
                assert available.status_code == 200
                assert [item["id"] for item in available.json()["items"]] == [str(free_id)]

                adjacent = availability(booked_end, booked_end + timedelta(hours=1), True)
                assert adjacent.status_code == 200
                assert {item["id"] for item in adjacent.json()["items"]} == {
                    str(blocked_id), str(free_id),
                }

                with migrated_db.begin() as connection:
                    connection.execute(
                        text(
                            "UPDATE reservations SET status = 'CANCELLED', "
                            "cancelled_at = now(), released_at = now() WHERE id = :id"
                        ),
                        {"id": reservation_id},
                    )
                    connection.execute(
                        text(
                            "UPDATE resource_allocations SET released_at = now() "
                            "WHERE reservation_id = :id"
                        ),
                        {"id": reservation_id},
                    )
                session.expire_all()
                released = availability(
                    booked_start + timedelta(minutes=30),
                    booked_end + timedelta(minutes=30),
                    True,
                )
                assert released.status_code == 200
                assert {item["id"] for item in released.json()["items"]} == {
                    str(blocked_id), str(free_id),
                }
        finally:
            app.dependency_overrides.clear()
