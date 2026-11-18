"""SCRUM-84: real Waitlist storage behind the authenticated HTTP contract.

Account/resource/Reservation responses are bounded HTTP fakes. Database writes,
ranking, ownership filters, transactions, and cancellation history are real.
"""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.models import WaitlistEntry
from test_endpoints import HEADERS, PATH, api  # noqa: F401 (fixture dependency)
from test_storage import storage_database  # noqa: F401 (isolated migrated schema)
from test_waitlist_integration import database, persisted_api  # noqa: F401 (shared fixtures)


def stored_rows(engine):
    """Include every persisted field, so a rejection cannot silently edit history."""
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(
            select(WaitlistEntry.__table__).order_by(WaitlistEntry.id),
        )]


def seed_history(engine, body):
    with Session(engine) as session:
        session.add(WaitlistEntry(
            user_id=99, resource_id=body["resourceId"],
            desired_start=datetime.fromisoformat(body["desiredStart"]),
            desired_end=datetime.fromisoformat(body["desiredEnd"]), status="CANCELLED",
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
            updated_at=datetime(2025, 1, 2, tzinfo=UTC),
        ))
        session.commit()
    return stored_rows(engine)


@pytest.mark.parametrize("path,code", [
    ("/api/v1/users/me", "ACCOUNT_CHECK_UNAVAILABLE"),
    ("/api/v1/resources/11", "RESOURCE_SERVICE_UNAVAILABLE"),
    ("/api/v1/reservations/booking-rules", "BOOKING_RULES_UNAVAILABLE"),
    ("/api/v1/reservations/availability", "AVAILABILITY_CHECK_UNAVAILABLE"),
])
@pytest.mark.parametrize("failure", [
    "unavailable", "timeout", "connection", "redirect", "invalid-json", "incomplete",
])
def test_failed_dependency_preserves_all_stored_data(
    persisted_api, database, path, code, failure,  # noqa: F811
):
    state = persisted_api
    before = seed_history(database, state["body"])
    failures = {
        "unavailable": httpx.Response(503),
        "timeout": httpx.ReadTimeout("simulated dependency timeout"),
        "connection": httpx.ConnectError("simulated dependency outage"),
        "redirect": httpx.Response(307, headers={"Location": "https://example.invalid"}),
        "invalid-json": httpx.Response(200, content=b"not JSON"),
        "incomplete": httpx.Response(200, json={}),
    }
    state["overrides"][path] = failures[failure]

    response = state["client"].post(PATH, headers=HEADERS, json=state["body"])

    assert response.status_code == 503, response.text
    assert response.json()["detail"]["code"] == code
    assert response.json()["detail"]["retryable"] is True
    assert response.headers["Retry-After"] == "5"
    assert response.headers["Cache-Control"] == "no-store"
    assert stored_rows(database) == before
    assert all(client.is_closed for client in state["clients"])
    assert sum(request.url.path == path for request in state["requests"]) == 1


@pytest.mark.parametrize("path", [
    "/api/v1/users/me", "/api/v1/resources/11",
    "/api/v1/reservations/booking-rules", "/api/v1/reservations/availability",
])
def test_actual_auth_rejection_preserves_history(persisted_api, database, path):  # noqa: F811
    state = persisted_api
    before = seed_history(database, state["body"])
    state["overrides"][path] = httpx.Response(401)

    response = state["client"].post(PATH, headers=HEADERS, json=state["body"])

    assert response.status_code == 401, response.text
    assert response.json()["detail"]["code"] == "INVALID_OR_INACTIVE_ACCOUNT"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert stored_rows(database) == before


@pytest.mark.parametrize("case,status,code", [
    ("missing-resource", 404, "RESOURCE_NOT_FOUND"),
    ("disabled", 409, "RESOURCE_UNAVAILABLE"),
    ("maintenance", 409, "RESOURCE_UNAVAILABLE"),
    ("retired", 409, "RESOURCE_UNAVAILABLE"),
    ("available", 409, "RESOURCE_ALREADY_AVAILABLE"),
    ("resource-id-type", 422, "VALIDATION_ERROR"),
    ("resource-id-range", 422, "VALIDATION_ERROR"),
    ("missing-offset", 422, "VALIDATION_ERROR"),
    ("owner-injection", 422, "VALIDATION_ERROR"),
    ("past", 422, "INVALID_TIME_RANGE"),
    ("empty-interval", 422, "INVALID_TIME_RANGE"),
    ("short", 422, "DURATION_OUT_OF_RANGE"),
    ("long", 422, "DURATION_OUT_OF_RANGE"),
    ("advance-window", 422, "OUTSIDE_BOOKING_WINDOW"),
])
def test_invalid_join_preserves_existing_history(
    persisted_api, database, case, status, code,  # noqa: F811
):
    state = persisted_api
    body = dict(state["body"])
    before = seed_history(database, body)
    start = datetime.fromisoformat(body["desiredStart"])
    if case == "missing-resource":
        state["overrides"]["/api/v1/resources/11"] = httpx.Response(
            404, json={"detail": {"code": "RESOURCE_NOT_FOUND"}},
        )
    elif case in {"disabled", "maintenance", "retired"}:
        state["resource"]["status"] = case.upper()
    elif case == "available":
        state["available"] = True
    elif case == "resource-id-type":
        body["resourceId"] = "11"
    elif case == "resource-id-range":
        body["resourceId"] = 0
    elif case == "missing-offset":
        body["desiredStart"] = start.replace(tzinfo=None).isoformat()
    elif case == "owner-injection":
        body["userId"] = "99"
    elif case == "past":
        start = datetime.now(UTC) - timedelta(days=1)
        body.update(desiredStart=start.isoformat(),
                    desiredEnd=(start + timedelta(hours=1)).isoformat())
    elif case == "empty-interval":
        body["desiredEnd"] = body["desiredStart"]
    elif case in {"short", "long"}:
        duration = timedelta(minutes=14 if case == "short" else 121)
        body["desiredEnd"] = (start + duration).isoformat()
    elif case == "advance-window":
        start = datetime.now(UTC) + timedelta(days=8)
        body.update(desiredStart=start.isoformat(),
                    desiredEnd=(start + timedelta(hours=1)).isoformat())

    response = state["client"].post(PATH, headers=HEADERS, json=body)

    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code
    assert response.headers["Cache-Control"] == "no-store"
    assert stored_rows(database) == before


def test_api_positions_use_exact_queues_timestamp_and_id(
    persisted_api, database, monkeypatch,  # noqa: F811
):
    state = persisted_api
    start = datetime.fromisoformat(state["body"]["desiredStart"])
    end = datetime.fromisoformat(state["body"]["desiredEnd"])
    joined_at = datetime(2025, 1, 1, tzinfo=UTC)

    def entry(user, *, status="WAITING", resource=11, desired_start=start,
              desired_end=end, joined=joined_at):
        return WaitlistEntry(
            user_id=user, resource_id=resource, desired_start=desired_start,
            desired_end=desired_end, status=status, created_at=joined,
        )

    rows = [
        entry(201, joined=joined_at + timedelta(seconds=1)),
        entry(202, joined=joined_at + timedelta(seconds=3)),
        entry(17, joined=joined_at + timedelta(seconds=3)),
        entry(203, status="CANCELLED"),
        entry(204, status="CLAIMED"),
        entry(205, status="OFFER_EXPIRED"),
        entry(17, desired_end=end + timedelta(minutes=15)),
        entry(17, desired_start=start + timedelta(minutes=15)),
        entry(17, resource=12),
    ]
    with Session(database) as session:
        session.add_all(rows)
        session.flush()
        ids = [str(row.id) for row in rows]
        session.commit()
        from uuid import uuid4
        from app.internal_service import acknowledge_queue_offer, select_queue_entry
        operation_id = uuid4()
        select_queue_entry(session, operation_id, 11, start, end, excluded_entry_ids=(int(ids[0]),))
        acknowledge_queue_offer(session, operation_id, int(ids[1]), 73)
    monkeypatch.setattr("app.router.request_offer_leave", lambda *_: "LEAVE_RECORDED")

    client = state["client"]
    response = client.get(PATH, headers=HEADERS)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    # Personal listing order is join time then ID, not insertion or slot time.
    assert [item["id"] for item in items] == [ids[6], ids[7], ids[8], ids[2]]
    assert {item["id"]: item["position"] for item in items} == {
        ids[6]: 1, ids[7]: 1, ids[8]: 1, ids[2]: 3,
    }
    assert all("userId" not in item for item in items)
    before = stored_rows(database)
    assert client.delete(f"{PATH}/{ids[0]}", headers=HEADERS).status_code == 404
    assert stored_rows(database) == before

    # Both earlier WAITING and OFFERED owners may leave; other queues stay at 1.
    for owner, entry_id, expected_position in [(201, ids[0], 2), (202, ids[1], 1)]:
        state["identity"]["id"] = str(owner)
        left = client.delete(f"{PATH}/{entry_id}", headers=HEADERS)
        assert left.status_code == 200, left.text
        assert left.json()["status"] == "CANCELLED"
        assert left.json()["position"] is None
        before_retry = stored_rows(database)
        assert client.delete(f"{PATH}/{entry_id}", headers=HEADERS).json() == left.json()
        assert stored_rows(database) == before_retry
        state["identity"]["id"] = "17"
        listed = client.get(PATH, headers=HEADERS).json()["items"]
        assert {item["id"]: item["position"] for item in listed} == {
            ids[6]: 1, ids[7]: 1, ids[8]: 1, ids[2]: expected_position,
        }
    with Session(database) as session:
        assert session.get(WaitlistEntry, int(ids[0])).created_at == (
            joined_at + timedelta(seconds=1)
        )
        assert session.get(WaitlistEntry, int(ids[0])).status == "CANCELLED"


@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
def test_join_only_records_waitlist_interest(persisted_api, database, kind):  # noqa: F811
    state = persisted_api
    state["resource"]["kind"] = kind
    before_tables = set(inspect(database).get_table_names())
    response = state["client"].post(PATH, headers=HEADERS, json=state["body"])

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "WAITING"
    assert len(stored_rows(database)) == 1
    assert set(inspect(database).get_table_names()) == before_tables
    assert not {"reservations", "resource_allocations"}.intersection(before_tables)
    with database.connect() as connection:
        assert connection.scalar(text("SELECT id FROM backend_sentinel")) == 42
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == (
            "backend_revision"
        )
    assert [(request.method, request.url.path) for request in state["requests"]] == [
        ("GET", "/api/v1/users/me"),
        ("GET", "/api/v1/resources/11"),
        ("GET", "/api/v1/reservations/booking-rules"),
        ("POST", "/api/v1/reservations/availability"),
    ]
