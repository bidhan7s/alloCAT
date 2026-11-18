"""Owner privacy, FIFO positions and concurrent mutations on real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.main import app
from app.internal_service import acknowledge_queue_offer, select_queue_entry
from app.models import WaitlistEntry
from app.schemas import WaitlistJoin
from app.service import join_waitlist, leave_waitlist, list_personal
from test_endpoints import HEADERS, PATH, api  # noqa: F401 (shared fixture)
from test_storage import storage_database  # noqa: F401 (isolated migrated schema)


@pytest.fixture
def database(storage_database):  # noqa: F811 (pytest fixture dependency)
    engine, _ = storage_database
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_operations, waitlist_entries RESTART IDENTITY"))
    return engine


@pytest.fixture
def persisted_api(api, database):  # noqa: F811 (pytest fixture dependency)
    def sessions():
        with Session(database) as session:
            yield session

    app.dependency_overrides[get_db] = sessions
    return api


def test_join_list_leave_history_and_rejoin(persisted_api, database):
    state = persisted_api
    client = state["client"]
    body = state["body"]
    joined = client.post(PATH, json=body, headers=HEADERS)
    assert joined.status_code == 201, joined.text
    entry = joined.json()
    assert entry["status"] == "WAITING" and entry["position"] == 1
    assert client.get(PATH, headers=HEADERS).json() == {"items": [entry]}

    duplicate = client.post(PATH, json=body, headers=HEADERS)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "WAITLIST_ENTRY_EXISTS"
    state["identity"]["id"] = "18"
    assert client.get(PATH, headers=HEADERS).json() == {"items": []}
    assert client.delete(f"{PATH}/{entry['id']}", headers=HEADERS).status_code == 404
    assert client.delete(f"{PATH}/99999", headers=HEADERS).status_code == 404

    second = client.post(PATH, json=body, headers=HEADERS)
    assert second.status_code == 201
    assert second.json()["position"] == 2
    state["identity"]["id"] = "17"
    left = client.delete(f"{PATH}/{entry['id']}", headers=HEADERS)
    assert left.status_code == 200
    assert left.json()["status"] == "CANCELLED" and left.json()["position"] is None
    assert client.delete(f"{PATH}/{entry['id']}", headers=HEADERS).json() == left.json()
    assert client.get(PATH, headers=HEADERS).json() == {"items": []}
    state["identity"]["id"] = "18"
    assert client.get(PATH, headers=HEADERS).json()["items"][0]["position"] == 1
    state["identity"]["id"] = "17"
    rejoined = client.post(PATH, json=body, headers=HEADERS)
    assert rejoined.status_code == 201 and rejoined.json()["id"] != entry["id"]
    assert rejoined.json()["position"] == 2
    with Session(database) as session:
        rows = list(session.scalars(select(WaitlistEntry).order_by(WaitlistEntry.id)))
        assert [r.status for r in rows] == ["CANCELLED", "WAITING", "WAITING"]
        assert rows[0].created_at == datetime.fromisoformat(entry["createdAt"])


def data():
    start = datetime.now(UTC) + timedelta(days=1)
    return WaitlistJoin.model_validate({
        "resourceId": 11, "desiredStart": start.isoformat(),
        "desiredEnd": (start + timedelta(hours=1)).isoformat(),
    })


def test_positions_include_offered_and_use_exact_interval_and_id_ties(database):
    request = data()
    created = datetime.now(UTC)
    with Session(database) as session:
        session.add_all([
            WaitlistEntry(user_id=user, resource_id=resource, desired_start=start,
                          desired_end=request.desired_end, status=status, created_at=created)
            for user, resource, start, status in [
                (1, 11, request.desired_start, "WAITING"),
                (2, 11, request.desired_start, "CANCELLED"),
                (3, 11, request.desired_start, "WAITING"),
                (4, 11, request.desired_start + timedelta(minutes=15), "WAITING"),
                (5, 12, request.desired_start, "WAITING"),
            ]
        ])
        session.commit()
        operation_id = uuid4()
        selected = select_queue_entry(session, operation_id, 11,
                                      request.desired_start, request.desired_end)
        acknowledge_queue_offer(session, operation_id, int(selected["entry"]["id"]), 73)
        assert list_personal(session, 3).items[0].position == 2
        assert list_personal(session, 4).items[0].position == 1
        assert list_personal(session, 5).items[0].position == 1
        assert list_personal(session, 2).items == []
        original = list_personal(session, 1).items[0]
        cancelled = leave_waitlist(session, 1, int(original.id),
                                   decide_offer_leave=lambda _: "LEAVE_RECORDED")
        assert cancelled.status == "CANCELLED"
        assert list_personal(session, 3).items[0].position == 1


def test_concurrent_duplicate_join_has_one_winner(database):
    request = data()
    barrier = Barrier(2)

    def join():
        from fastapi import HTTPException
        with Session(database) as session:
            barrier.wait(timeout=10)
            try:
                return join_waitlist(session, 17, request).status
            except HTTPException as exc:
                return exc.detail["code"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: join(), range(2)))
    assert sorted(results) == ["WAITING", "WAITLIST_ENTRY_EXISTS"]
    with Session(database) as session:
        assert len(list_personal(session, 17).items) == 1


def test_concurrent_leave_is_idempotent(database):
    request = data()
    with Session(database) as session:
        entry_id = int(join_waitlist(session, 17, request).id)
    barrier = Barrier(2)

    def leave():
        with Session(database) as session:
            barrier.wait(timeout=10)
            return leave_waitlist(session, 17, entry_id).status

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert list(executor.map(lambda _: leave(), range(2))) == ["CANCELLED", "CANCELLED"]


@pytest.mark.parametrize("path", [
    "/api/v1/users/me", "/api/v1/resources/11", "/api/v1/reservations/booking-rules",
    "/api/v1/reservations/availability",
])
def test_outages_do_not_create_persisted_entries(persisted_api, database, path):
    import httpx
    state = persisted_api
    state["overrides"][path] = httpx.Response(503)
    response = state["client"].post(PATH, json=state["body"], headers=HEADERS)
    assert response.status_code == 503 and response.json()["detail"]["retryable"]
    with Session(database) as session:
        assert list(session.scalars(select(WaitlistEntry))) == []
