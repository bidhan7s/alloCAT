"""SCRUM-57 fixture repeatability and PostgreSQL integration tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import Reservation, Resource, ResourceAllocation
from app.modules.users.models import User
from app.seed import DEMO_PASSWORD, generate_data, seed_database
import test_reservation_model


db = test_reservation_model.db


def test_generated_data_is_repeatable_and_covers_catalog():
    users, resources = generate_data()
    assert (users, resources) == generate_data()
    assert (users, resources) != generate_data(123)
    assert len(users) == len({u["email"] for u in users}) == 22
    assert len(resources) == len({r["name"] for r in resources}) == 30
    assert len({r["category"] for r in resources}) == 6
    assert {u["role"] for u in users} == {"student", "administrator"}
    assert {r["status"] for r in resources} == {
        "ACTIVE", "MAINTENANCE", "DISABLED", "RETIRED"
    }
    for resource in resources:
        assert (resource["capacity"] is not None) == (resource["kind"] == "ROOM")
        assert (resource["equipment_type"] is not None) == (resource["kind"] == "EQUIPMENT")
        assert all(f == f.strip().lower() and f for f in resource["features"])


def test_non_development_environment_is_rejected_before_database_access():
    with pytest.raises(ValueError, match="APP_ENV"):
        seed_database(None, app_env="production")


def _snapshot(session, model):
    return [tuple(getattr(row, column.name) for column in model.__table__.columns)
            for row in session.scalars(select(model).order_by(model.id))]


def test_rerun_preserves_ids_hashes_timestamps_and_unrelated_rows(db):
    with Session(db) as session, session.begin():
        result = seed_database(session)
        assert (result.users_created, result.resources_created, result.categories) == (22, 30, 6)
    with Session(db) as session, session.begin():
        before = (_snapshot(session, User), _snapshot(session, Resource))
        result = seed_database(session)
        assert result.users_created == result.resources_created == 0
        assert before == (_snapshot(session, User), _snapshot(session, Resource))
        unrelated = User(email="unrelated@example.com", name="Keep Me",
                         password_hash="untouched", role="student", status="SUSPENDED")
        session.add(unrelated)
        session.flush()
        seed_database(session, seed=123)
        session.refresh(unrelated)
        assert (unrelated.name, unrelated.password_hash, unrelated.status) == (
            "Keep Me", "untouched", "SUSPENDED"
        )
        assert session.scalar(select(func.count()).select_from(Resource)) == 30


def test_cli_can_be_repeated(db):
    env = {**os.environ, "DATABASE_URL": db.url.render_as_string(hide_password=False),
           "APP_ENV": "test"}
    for run in range(2):
        result = subprocess.run(
            [sys.executable, "-m", "app.seed"],
            cwd=Path(__file__).resolve().parents[1], env=env,
            capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        assert "Seed complete:" in result.stdout
        if run == 1:
            assert "0 users and 0 resources created" in result.stdout


def test_failure_rolls_back_all_changes(db):
    with Session(db) as session:
        before = (_snapshot(session, User), _snapshot(session, Resource))
    with pytest.raises(RuntimeError, match="simulated failure"):
        with Session(db) as session, session.begin():
            seed_database(session, seed=999)
            raise RuntimeError("simulated failure")
    with Session(db) as session:
        assert before == (_snapshot(session, User), _snapshot(session, Resource))


def test_rerun_preserves_existing_reservation_and_allocation(db):
    with Session(db) as session, session.begin():
        seed_database(session)
        user = session.scalar(select(User).where(User.email == "demo.student01@example.com"))
        room = session.scalar(select(Resource).where(Resource.name == "Demo Group Study Room 01"))
        start = datetime(2030, 1, 1, tzinfo=UTC)
        booking = Reservation(user_id=user.id, resource_id=room.id, start_time=start,
                              end_time=start + timedelta(hours=1), status="CONFIRMED",
                              checkin_deadline=start + timedelta(minutes=15))
        session.add(booking)
        session.flush()
        allocation = ResourceAllocation(reservation_id=booking.id, resource_id=room.id,
                                        start_time=booking.start_time, end_time=booking.end_time)
        session.add(allocation)
        session.flush()
        booking_id, allocation_id = booking.id, allocation.id
    with Session(db) as session, session.begin():
        seed_database(session)
    with Session(db) as session:
        booking = session.get(Reservation, booking_id)
        allocation = session.get(ResourceAllocation, allocation_id)
        assert booking.status == "CONFIRMED"
        assert allocation.reservation_id == booking.id
        assert allocation.released_at is None


def test_ambiguous_resource_key_aborts_without_partial_updates(db):
    from sqlalchemy.exc import MultipleResultsFound

    with Session(db) as session, session.begin():
        seed_database(session)
    with Session(db) as session:
        before = _snapshot(session, User)
    with pytest.raises(MultipleResultsFound):
        with Session(db) as session, session.begin():
            session.add(Resource(**generate_data()[1][0]))
            session.flush()
            seed_database(session, seed=987)
    with Session(db) as session:
        assert before == _snapshot(session, User)
        assert session.scalar(select(func.count()).select_from(Resource)) == 30


def test_concurrent_seed_runs_do_not_duplicate_data(db):
    def run():
        with Session(db) as session, session.begin():
            return seed_database(session)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: run(), range(2)))
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(Resource)) == 30
        assert session.scalar(select(func.count()).select_from(User).where(
            User.email.like("demo.%@example.com")
        )) == 22


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_seeded_accounts_can_login_and_load_profile(db, monkeypatch, role):
    monkeypatch.setattr(settings, "jwt_secret", "seed-test-signing-key-at-least-32-bytes")
    with Session(db) as session, session.begin():
        seed_database(session)

    def session_override():
        with Session(db) as session:
            yield session

    app.dependency_overrides[get_db] = session_override
    try:
        with TestClient(app) as client:
            login = client.post("/api/v1/auth/login", json={
                "email": f"demo.{role}01@example.com", "password": DEMO_PASSWORD,
            })
            assert login.status_code == 200, login.text
            profile = client.get("/api/v1/users/me", headers={
                "Authorization": f"Bearer {login.json()['accessToken']}"
            })
            assert profile.status_code == 200
            assert profile.json()["role"] == role
    finally:
        app.dependency_overrides.pop(get_db, None)
