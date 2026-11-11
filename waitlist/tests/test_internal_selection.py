"""Selection service behavior with real PostgreSQL transactions and locks."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.internal_service import select_queue_entry
from app.models import WaitlistEntry, WaitlistOperation
from app.repository import get_entry_for_update
from app.service import leave_waitlist
from test_storage import END, START, entry, storage_database  # noqa: F401 (shared fixture)
from test_waitlist_operation_storage import acknowledgment


@pytest.fixture
def operations(storage_database):  # noqa: F811 (pytest fixture dependency)
    engine, _ = storage_database
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_operations, waitlist_entries RESTART IDENTITY"))
    return engine


def seed_waiters(database):
    joined = datetime(2029, 1, 1, tzinfo=UTC)
    with Session(database) as session:
        first = entry(user_id=1, created_at=joined)
        second = entry(user_id=2, created_at=joined)
        session.add_all([first, second])
        session.commit()
        return first.id, second.id


def select_candidate(database, **changes):
    values = dict(
        operation_id=uuid4(), resource_id=11, desired_start=START, desired_end=END,
    )
    values.update(changes)
    with Session(database) as session:
        return select_queue_entry(session, **values)


def stored_entries(database):
    with database.connect() as connection:
        return list(connection.execute(select(WaitlistEntry.__table__).order_by(WaitlistEntry.id)))


def test_selection_returns_one_candidate_and_preserves_queue_history(operations):
    first_id, _ = seed_waiters(operations)
    before = stored_entries(operations)
    operation_id = uuid4()

    result = select_candidate(operations, operation_id=operation_id)

    assert result == {
        "operationId": str(operation_id),
        "entry": {
            "id": str(first_id), "userId": "1", "resourceId": "11",
            "desiredStart": START.isoformat(), "desiredEnd": END.isoformat(),
        },
    }
    assert stored_entries(operations) == before
    with Session(operations) as session:
        saved = session.get(WaitlistOperation, ("SELECT", operation_id))
        assert saved.response_payload == result
        assert saved.entry_id == first_id and saved.http_status == 200
        assert saved.request_payload == {
            "operationId": str(operation_id), "resourceId": "11",
            "desiredStart": START.isoformat(), "desiredEnd": END.isoformat(),
            "excludedEntryIds": [],
        }


def test_fifo_uses_join_time_before_entry_id(operations):
    with Session(operations) as session:
        later = entry(user_id=1, created_at=datetime(2029, 1, 2, tzinfo=UTC))
        earlier = entry(user_id=2, created_at=datetime(2029, 1, 1, tzinfo=UTC))
        session.add_all([later, earlier])
        session.commit()
        earlier_id = earlier.id
        assert later.id < earlier_id

    assert select_candidate(operations)["entry"]["id"] == str(earlier_id)


@pytest.mark.parametrize("changes", [
    {"resource_id": 12},
    {"desired_start": START + timedelta(minutes=1)},
    {"desired_end": END + timedelta(minutes=1)},
    {"status": "OFFERED"}, {"status": "CANCELLED"},
    {"status": "CLAIMED"}, {"status": "OFFER_EXPIRED"},
])
def test_selection_ignores_other_queues_and_nonwaiting_entries(operations, changes):
    with Session(operations) as session:
        session.add(entry(**changes))
        session.commit()

    assert select_candidate(operations)["entry"] is None


def test_exclusions_advance_selection_without_cancelling_entries(operations):
    first_id, second_id = seed_waiters(operations)
    before = stored_entries(operations)

    result = select_candidate(operations, excluded_entry_ids=(first_id,))
    exhausted = select_candidate(operations, excluded_entry_ids=(first_id, second_id))

    assert result["entry"]["id"] == str(second_id)
    assert exhausted["entry"] is None
    assert stored_entries(operations) == before


def test_retry_in_a_new_session_returns_the_saved_candidate(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    original = select_candidate(operations, operation_id=operation_id)
    # A newly inserted earlier row must not replace a recorded selection.
    with Session(operations) as session:
        session.add(entry(user_id=3, created_at=datetime(2028, 1, 1, tzinfo=UTC)))
        session.commit()

    repeated = select_candidate(operations, operation_id=operation_id)

    assert repeated == original and repeated["entry"]["id"] == str(first_id)
    with Session(operations) as session:
        assert len(list(session.scalars(select(WaitlistOperation)))) == 1


def test_empty_retry_stays_empty_until_a_new_operation_is_used(operations):
    operation_id = uuid4()
    original = select_candidate(operations, operation_id=operation_id)
    first_id, _ = seed_waiters(operations)

    assert select_candidate(operations, operation_id=operation_id) == original
    assert original == {"operationId": str(operation_id), "entry": None}
    assert select_candidate(operations)["entry"]["id"] == str(first_id)


def test_equivalent_timezone_inputs_replay_the_same_operation(operations):
    seed_waiters(operations)
    operation_id = uuid4()
    original = select_candidate(operations, operation_id=operation_id)
    offset = timezone(timedelta(hours=-6))

    repeated = select_candidate(
        operations, operation_id=operation_id,
        desired_start=START.astimezone(offset), desired_end=END.astimezone(offset),
    )

    assert repeated == original


@pytest.mark.parametrize("changes", [
    {"resource_id": 12}, {"desired_start": START + timedelta(minutes=1)},
    {"desired_end": END + timedelta(minutes=1)}, {"excluded_entry_ids": (999,)},
])
def test_changed_request_conflicts_without_overwriting_the_result(operations, changes):
    seed_waiters(operations)
    operation_id = uuid4()
    original = select_candidate(operations, operation_id=operation_id)
    before = stored_entries(operations)

    with pytest.raises(HTTPException) as error:
        select_candidate(operations, operation_id=operation_id, **changes)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert stored_entries(operations) == before
    assert select_candidate(operations, operation_id=operation_id) == original


def test_mutating_a_returned_response_does_not_change_the_saved_result(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    with Session(operations) as session:
        result = select_queue_entry(session, operation_id, 11, START, END)
        result["entry"]["id"] = "999"
        assert select_queue_entry(session, operation_id, 11, START, END)["entry"]["id"] == (
            str(first_id)
        )


def test_student_leaving_invalidates_replay_without_selecting_someone_else(operations):
    first_id, second_id = seed_waiters(operations)
    operation_id = uuid4()
    original = select_candidate(operations, operation_id=operation_id)
    with Session(operations) as session:
        leave_waitlist(session, 1, first_id)

    with pytest.raises(HTTPException) as error:
        select_candidate(operations, operation_id=operation_id)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    with Session(operations) as session:
        assert session.get(WaitlistOperation, ("SELECT", operation_id)).response_payload == original
        assert session.get(WaitlistEntry, first_id).status == "CANCELLED"
    assert select_candidate(operations)["entry"]["id"] == str(second_id)


@pytest.mark.parametrize("status", ["CLAIMED", "OFFER_EXPIRED"])
def test_terminal_candidate_cannot_be_replayed_as_waiting(operations, status):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    with Session(operations) as session:
        session.get(WaitlistEntry, first_id).status = status
        session.commit()

    with pytest.raises(HTTPException) as error:
        select_candidate(operations, operation_id=operation_id)

    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"


@pytest.mark.parametrize("record", ["same", "other", "failed", "wrong_entry", "missing"])
def test_offered_candidate_requires_its_own_successful_acknowledgment(operations, record):
    first_id, second_id = seed_waiters(operations)
    operation_id = uuid4()
    original = select_candidate(operations, operation_id=operation_id)
    with Session(operations) as session:
        session.get(WaitlistEntry, first_id).status = "OFFERED"
        # Seed the stored outcome; acknowledgment implementation is a later slice.
        if record != "missing":
            session.add(acknowledgment(
                operation_id=uuid4() if record == "other" else operation_id,
                entry_id=second_id if record == "wrong_entry" else first_id,
                http_status=409 if record == "failed" else 200,
            ))
        session.commit()

    if record == "same":
        assert select_candidate(operations, operation_id=operation_id) == original
    else:
        with pytest.raises(HTTPException) as error:
            select_candidate(operations, operation_id=operation_id)
        assert error.value.detail["code"] == "OPERATION_CONFLICT"


@pytest.mark.parametrize("changes, code", [
    ({"operation_id": "invalid"}, "VALIDATION_ERROR"),
    ({"resource_id": True}, "VALIDATION_ERROR"),
    ({"resource_id": 0}, "VALIDATION_ERROR"),
    ({"resource_id": 9223372036854775808}, "VALIDATION_ERROR"),
    ({"excluded_entry_ids": (-1,)}, "VALIDATION_ERROR"),
    ({"desired_start": START.replace(tzinfo=None)}, "VALIDATION_ERROR"),
    ({"desired_start": END}, "INVALID_TIME_RANGE"),
    ({"desired_start": END + timedelta(minutes=1)}, "INVALID_TIME_RANGE"),
    ({"desired_start": datetime.min.replace(tzinfo=timezone(timedelta(hours=1)))}, "VALIDATION_ERROR"),
])
def test_invalid_inputs_leave_storage_unchanged(operations, changes, code):
    seed_waiters(operations)
    before = stored_entries(operations)

    with pytest.raises(HTTPException) as error:
        select_candidate(operations, **changes)

    assert error.value.status_code == 422 and error.value.detail["code"] == code
    assert stored_entries(operations) == before
    with Session(operations) as session:
        assert list(session.scalars(select(WaitlistOperation))) == []


def test_simultaneous_identical_requests_return_one_saved_result(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    barrier = Barrier(2)

    def select_once():
        with Session(operations) as session:
            connection = session.connection()
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            synchronized = False

            @event.listens_for(connection, "after_cursor_execute")
            def synchronize_first_read(conn, cursor, statement, parameters, context, executemany):
                nonlocal synchronized
                if not synchronized and "FROM waitlist_operations" in statement:
                    synchronized = True
                    # Both real reads finish before either request can insert.
                    barrier.wait(timeout=10)

            return select_queue_entry(session, operation_id, 11, START, END)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: select_once(), range(2)))

    assert results[0] == results[1]
    assert results[0]["entry"]["id"] == str(first_id)
    with Session(operations) as session:
        assert len(list(session.scalars(select(WaitlistOperation)))) == 1


def test_locked_first_candidate_is_retryable_instead_of_skipping_fifo(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    with Session(operations) as holder:
        get_entry_for_update(holder, first_id)
        with Session(operations) as contender:
            contender.execute(text("SET LOCAL lock_timeout = '100ms'"))
            with pytest.raises(HTTPException) as error:
                select_queue_entry(contender, operation_id, 11, START, END)
            assert error.value.status_code == 503
            assert error.value.detail["code"] == "WAITLIST_STORAGE_UNAVAILABLE"
            assert error.value.detail["retryable"] is True
            assert error.value.headers["Retry-After"] == "5"
            assert contender.get(WaitlistOperation, ("SELECT", operation_id)) is None

    assert select_candidate(operations, operation_id=operation_id)["entry"]["id"] == str(first_id)


def test_failed_commit_rolls_back_the_selection_result_and_allows_retry(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    with Session(operations) as session:
        victim_pid = session.scalar(text("SELECT pg_backend_pid()"))

        @event.listens_for(session, "before_commit", once=True)
        def disconnect_before_commit(current_session):
            # Terminate only this test session after its insert, before commit.
            with operations.connect().execution_options(isolation_level="AUTOCOMMIT") as killer:
                assert killer.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": victim_pid})

        with pytest.raises(HTTPException) as error:
            select_queue_entry(session, operation_id, 11, START, END)

        assert error.value.status_code == 503
        assert error.value.detail["code"] == "WAITLIST_STORAGE_UNAVAILABLE"
    with Session(operations) as session:
        assert session.get(WaitlistOperation, ("SELECT", operation_id)) is None
        assert session.get(WaitlistEntry, first_id).status == "WAITING"
    assert select_candidate(operations, operation_id=operation_id)["entry"]["id"] == str(first_id)
