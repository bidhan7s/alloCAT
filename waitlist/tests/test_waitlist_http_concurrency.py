"""SCRUM-84: race actual API requests with independent PostgreSQL sessions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.main import app
from app.models import WaitlistEntry
from app import router
from test_endpoints import HEADERS, PATH, api  # noqa: F401 (fixture dependency)
from test_storage import storage_database  # noqa: F401 (isolated migrated schema)
from test_waitlist_integration import database, persisted_api  # noqa: F401 (shared fixtures)


def synchronize_handler(monkeypatch, name):
    real_handler = getattr(router, name)
    barrier = Barrier(2)

    def synchronized(session, *args, **kwargs):
        # Acquire separate connections and finish both validations before racing.
        session.execute(text("SET LOCAL lock_timeout = '5s'"))
        barrier.wait(timeout=10)
        return real_handler(session, *args, **kwargs)

    monkeypatch.setattr(router, name, synchronized)


def parallel_requests(method, paths, bodies):
    def request(index):
        with TestClient(app) as client:
            return client.request(method, paths[index], headers=HEADERS, json=bodies[index])

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(request, index) for index in range(2)]
        return [future.result(timeout=20) for future in futures]


@pytest.mark.parametrize("equivalent_offset", [False, True])
def test_concurrent_api_duplicate_join_commits_once(
    persisted_api, database, monkeypatch, equivalent_offset,  # noqa: F811
):
    body = dict(persisted_api["body"])
    second = dict(body)
    if equivalent_offset:
        offset = timezone(timedelta(hours=-6))
        for field in ("desiredStart", "desiredEnd"):
            second[field] = datetime.fromisoformat(second[field]).astimezone(offset).isoformat()
    synchronize_handler(monkeypatch, "join_waitlist")

    responses = parallel_requests("POST", [PATH, PATH], [body, second])

    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(response for response in responses if response.status_code == 201)
    loser = next(response for response in responses if response.status_code == 409)
    assert loser.json()["detail"]["code"] == "WAITLIST_ENTRY_EXISTS"
    assert winner.json()["position"] == 1
    assert all(response.headers["Cache-Control"] == "no-store" for response in responses)
    with Session(database) as session:
        stored = list(session.scalars(select(WaitlistEntry)))
        assert len(stored) == 1
        assert str(stored[0].id) == winner.json()["id"]
        assert stored[0].user_id == 17 and stored[0].resource_id == 11
        assert stored[0].desired_start == datetime.fromisoformat(body["desiredStart"])
        assert stored[0].desired_end == datetime.fromisoformat(body["desiredEnd"])


def test_concurrent_overlapping_but_distinct_queues_both_join(
    persisted_api, database, monkeypatch,  # noqa: F811
):
    first = dict(persisted_api["body"])
    second = {**first, "desiredEnd": (
        datetime.fromisoformat(first["desiredEnd"]) + timedelta(minutes=15)
    ).isoformat()}
    synchronize_handler(monkeypatch, "join_waitlist")

    responses = parallel_requests("POST", [PATH, PATH], [first, second])

    assert [response.status_code for response in responses] == [201, 201]
    assert [response.json()["position"] for response in responses] == [1, 1]
    assert len({response.json()["id"] for response in responses}) == 2
    listed = persisted_api["client"].get(PATH, headers=HEADERS)
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 2


def test_concurrent_api_leave_preserves_history_and_updates_positions(
    persisted_api, database, monkeypatch,  # noqa: F811
):
    state = persisted_api
    joined = state["client"].post(PATH, headers=HEADERS, json=state["body"])
    assert joined.status_code == 201, joined.text
    entry = joined.json()
    with Session(database) as session:
        session.add(WaitlistEntry(
            user_id=18, resource_id=11,
            desired_start=datetime.fromisoformat(entry["desiredStart"]),
            desired_end=datetime.fromisoformat(entry["desiredEnd"]),
            created_at=datetime.fromisoformat(entry["createdAt"]) + timedelta(seconds=1),
        ))
        session.commit()
    synchronize_handler(monkeypatch, "leave_waitlist")
    path = f"{PATH}/{entry['id']}"

    responses = parallel_requests("DELETE", [path, path], [None, None])

    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert responses[0].json()["status"] == "CANCELLED"
    assert responses[0].json()["position"] is None
    assert state["client"].get(PATH, headers=HEADERS).json() == {"items": []}
    state["identity"]["id"] = "18"
    listed = state["client"].get(PATH, headers=HEADERS).json()["items"]
    assert len(listed) == 1 and listed[0]["position"] == 1
    with Session(database) as session:
        rows = list(session.scalars(select(WaitlistEntry).order_by(WaitlistEntry.id)))
        assert len(rows) == 2
        assert rows[0].id == int(entry["id"]) and rows[0].status == "CANCELLED"
        assert rows[0].created_at == datetime.fromisoformat(entry["createdAt"])
        assert rows[1].status == "WAITING"
