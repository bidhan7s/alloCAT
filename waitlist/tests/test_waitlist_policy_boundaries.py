"""SCRUM-84: exact booking-policy boundaries under a controlled API clock."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import WaitlistEntry
from test_endpoints import HEADERS, PATH, api  # noqa: F401 (fixture dependency)
from test_storage import storage_database  # noqa: F401 (isolated migrated schema)
from test_waitlist_integration import database, persisted_api  # noqa: F401 (shared fixtures)

NOW = datetime(2030, 1, 5, 12, tzinfo=UTC)
MICROSECOND = timedelta(microseconds=1)


@pytest.fixture
def clock(monkeypatch):
    class ControlledClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)

    monkeypatch.setattr("app.router.datetime", ControlledClock)


@pytest.mark.parametrize("start_offset,duration,code", [
    pytest.param(timedelta(0), timedelta(minutes=15), None, id="start-now-minimum"),
    pytest.param(-MICROSECOND, timedelta(minutes=60), "INVALID_TIME_RANGE", id="past-by-1us"),
    pytest.param(timedelta(days=1), timedelta(0), "INVALID_TIME_RANGE", id="empty"),
    pytest.param(timedelta(days=1), -MICROSECOND, "INVALID_TIME_RANGE", id="reversed"),
    pytest.param(timedelta(days=1), timedelta(minutes=15) - MICROSECOND,
                 "DURATION_OUT_OF_RANGE", id="below-minimum-by-1us"),
    pytest.param(timedelta(days=1), timedelta(minutes=15), None, id="minimum-inclusive"),
    pytest.param(timedelta(days=1), timedelta(minutes=90), None, id="configured-maximum"),
    pytest.param(timedelta(days=1), timedelta(minutes=90) + MICROSECOND,
                 "DURATION_OUT_OF_RANGE", id="above-maximum-by-1us"),
    pytest.param(timedelta(days=3), timedelta(minutes=60), None, id="advance-inclusive"),
    pytest.param(timedelta(days=3) + MICROSECOND, timedelta(minutes=60),
                 "OUTSIDE_BOOKING_WINDOW", id="outside-advance-by-1us"),
    pytest.param(timedelta(days=1, seconds=7), timedelta(minutes=15, seconds=13),
                 None, id="no-extra-slot-alignment-rule"),
])
def test_current_policy_boundaries_are_enforced(
    persisted_api, database, clock, start_offset, duration, code,  # noqa: F811
):
    state = persisted_api
    state["rules"] = {
        "minimumDurationMinutes": 15, "maximumDurationMinutes": 90, "advanceDays": 3,
    }
    start = NOW + start_offset
    body = {"resourceId": 11, "desiredStart": start.isoformat(),
            "desiredEnd": (start + duration).isoformat()}

    response = state["client"].post(PATH, headers=HEADERS, json=body)

    assert response.status_code == (422 if code else 201), response.text
    with Session(database) as session:
        rows = list(session.scalars(select(WaitlistEntry)))
        if code:
            assert response.json()["detail"]["code"] == code
            assert rows == []
            assert not any(request.url.path.endswith("/availability")
                           for request in state["requests"])
        else:
            assert len(rows) == 1
            assert rows[0].desired_start == start
            assert rows[0].desired_end == start + duration
            assert response.json()["position"] == 1


def test_changed_policy_is_read_again_before_a_repeat_join(
    persisted_api, database, clock,  # noqa: F811
):
    state = persisted_api
    state["rules"] = {
        "minimumDurationMinutes": 15, "maximumDurationMinutes": 90, "advanceDays": 3,
    }
    start = NOW + timedelta(days=1)
    body = {"resourceId": 11, "desiredStart": start.isoformat(),
            "desiredEnd": (start + timedelta(minutes=60)).isoformat()}
    first = state["client"].post(PATH, headers=HEADERS, json=body)
    assert first.status_code == 201, first.text
    state["rules"]["maximumDurationMinutes"] = 30
    state["requests"].clear()

    rejected = state["client"].post(PATH, headers=HEADERS, json=body)

    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["detail"]["code"] == "DURATION_OUT_OF_RANGE"
    assert any(request.url.path.endswith("/booking-rules") for request in state["requests"])
    assert not any(request.url.path.endswith("/availability") for request in state["requests"])
    with Session(database) as session:
        rows = list(session.scalars(select(WaitlistEntry)))
        assert len(rows) == 1 and str(rows[0].id) == first.json()["id"]
