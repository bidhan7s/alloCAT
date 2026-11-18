"""Acknowledgment service behavior with real PostgreSQL storage and races."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.internal_service import acknowledge_queue_offer
from app.models import WaitlistEntry, WaitlistOperation
from app.repository import get_entry_for_update
from app.service import leave_waitlist
from test_internal_selection import seed_waiters, select_candidate, stored_entries
from test_storage import storage_database  # noqa: F401 (shared fixture)


@pytest.fixture
def operations(storage_database):  # noqa: F811 (pytest fixture dependency)
    engine, _ = storage_database
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_operations, waitlist_entries RESTART IDENTITY"))
    return engine


def acknowledge(database, operation_id, entry_id, offer_id=73):
    with Session(database) as session:
        return acknowledge_queue_offer(session, operation_id, entry_id, offer_id)


def test_acknowledgment_saves_offered_state_and_response_together(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    selection = select_candidate(operations, operation_id=operation_id)
    with Session(operations) as session:
        original = session.get(WaitlistEntry, first_id)
        joined_at, user_id = original.created_at, original.user_id

    result = acknowledge(operations, operation_id, first_id)

    assert result == {
        "operationId": str(operation_id), "entryId": str(first_id),
        "offerId": "73", "status": "OFFERED",
    }
    with Session(operations) as session:
        row = session.get(WaitlistEntry, first_id)
        saved = session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id))
        assert row.status == "OFFERED"
        assert row.created_at == joined_at and row.user_id == user_id
        assert saved.http_status == 200 and saved.response_payload == result
        assert saved.entry_id == first_id and saved.offer_id == 73
        assert saved.request_payload == {
            "operationId": str(operation_id), "entryId": str(first_id), "offerId": "73",
        }
        assert session.get(WaitlistOperation, ("SELECT", operation_id)).response_payload == selection


def test_identical_retries_return_the_original_acknowledgment(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    original = acknowledge(operations, operation_id, first_id)
    before = stored_entries(operations)

    assert acknowledge(operations, operation_id, first_id) == original
    assert stored_entries(operations) == before
    with Session(operations) as session:
        assert len(list(session.scalars(select(WaitlistOperation)))) == 2


def test_successful_retry_after_leave_does_not_restore_the_entry(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    original = acknowledge(operations, operation_id, first_id)
    with Session(operations) as session:
        leave_waitlist(session, 1, first_id, decide_offer_leave=lambda _: "LEAVE_RECORDED")
    before = stored_entries(operations)

    assert acknowledge(operations, operation_id, first_id) == original
    assert stored_entries(operations) == before
    with Session(operations) as session:
        assert session.get(WaitlistEntry, first_id).status == "CANCELLED"


@pytest.mark.parametrize("selection", ["missing", "empty", "wrong_entry"])
def test_invalid_selection_records_a_repeatable_conflict(operations, selection):
    first_id, second_id = seed_waiters(operations)
    operation_id = uuid4()
    if selection != "missing":
        select_candidate(
            operations, operation_id=operation_id,
            excluded_entry_ids=(first_id, second_id) if selection == "empty" else (),
        )
    requested_entry = second_id if selection == "wrong_entry" else first_id
    before = stored_entries(operations)

    with pytest.raises(HTTPException) as original:
        acknowledge(operations, operation_id, requested_entry)
    with pytest.raises(HTTPException) as repeated:
        acknowledge(operations, operation_id, requested_entry)

    assert original.value.status_code == 409
    assert original.value.detail["code"] == "OPERATION_CONFLICT"
    assert repeated.value.detail == original.value.detail
    assert stored_entries(operations) == before
    with Session(operations) as session:
        saved = session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id))
        assert saved.http_status == 409
        assert saved.response_payload == {"detail": original.value.detail}


@pytest.mark.parametrize("status", ["CANCELLED", "CLAIMED", "OFFER_EXPIRED"])
def test_inactive_entry_records_a_repeatable_inactive_conflict(operations, status):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    with Session(operations) as session:
        if status == "CANCELLED":
            leave_waitlist(session, 1, first_id)
        else:
            session.get(WaitlistEntry, first_id).status = status
            session.commit()

    with pytest.raises(HTTPException) as original:
        acknowledge(operations, operation_id, first_id)
    with pytest.raises(HTTPException) as repeated:
        acknowledge(operations, operation_id, first_id)

    assert original.value.status_code == 409
    assert original.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert repeated.value.detail == original.value.detail
    with Session(operations) as session:
        assert session.get(WaitlistEntry, first_id).status == status
        assert session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)).http_status == 409


@pytest.mark.parametrize("field", ["entry_id", "offer_id"])
@pytest.mark.parametrize("saved_conflict", [False, True])
def test_changed_request_cannot_overwrite_a_saved_acknowledgment(operations, field, saved_conflict):
    first_id, second_id = seed_waiters(operations)
    operation_id = uuid4()
    if not saved_conflict:
        select_candidate(operations, operation_id=operation_id)
        acknowledge(operations, operation_id, first_id)
    else:
        with pytest.raises(HTTPException):
            acknowledge(operations, operation_id, first_id)
    with Session(operations) as session:
        saved = session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id))
        original = (saved.request_payload, saved.response_payload, saved.http_status)
    values = dict(entry_id=first_id, offer_id=73)
    values[field] = second_id if field == "entry_id" else 74
    before = stored_entries(operations)

    with pytest.raises(HTTPException) as error:
        acknowledge(operations, operation_id, **values)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert stored_entries(operations) == before
    with Session(operations) as session:
        saved = session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id))
        assert (saved.request_payload, saved.response_payload, saved.http_status) == original


def test_failed_acknowledgment_does_not_consume_an_entry_or_offer(operations):
    first_id, _ = seed_waiters(operations)
    with pytest.raises(HTTPException):
        acknowledge(operations, uuid4(), first_id)
    valid_operation = uuid4()
    select_candidate(operations, operation_id=valid_operation)

    assert acknowledge(operations, valid_operation, first_id)["status"] == "OFFERED"


@pytest.mark.parametrize("changes", [
    {"operation_id": "invalid"}, {"entry_id": True}, {"entry_id": 0},
    {"entry_id": 9223372036854775808}, {"offer_id": -1}, {"offer_id": False},
    {"offer_id": 9223372036854775808},
])
def test_invalid_inputs_do_not_change_entries_or_save_operations(operations, changes):
    first_id, _ = seed_waiters(operations)
    before = stored_entries(operations)
    values = dict(operation_id=uuid4(), entry_id=first_id, offer_id=73)
    values.update(changes)

    with pytest.raises(HTTPException) as error:
        acknowledge(operations, **values)

    assert error.value.status_code == 422 and error.value.detail["code"] == "VALIDATION_ERROR"
    assert stored_entries(operations) == before
    with Session(operations) as session:
        assert list(session.scalars(select(WaitlistOperation))) == []


@pytest.mark.parametrize("race", ["identical", "same_entry", "same_offer", "identical_conflict"])
def test_concurrent_acknowledgments_preserve_one_successful_binding(operations, race):
    first_id, second_id = seed_waiters(operations)
    first_operation = uuid4()
    second_operation = first_operation if race.startswith("identical") else uuid4()
    if race != "identical_conflict":
        select_candidate(operations, operation_id=first_operation)
        if second_operation != first_operation:
            select_candidate(
                operations, operation_id=second_operation,
                excluded_entry_ids=(first_id,) if race == "same_offer" else (),
            )
    requests = [
        (first_operation, first_id, 73),
        (second_operation, second_id if race == "same_offer" else first_id,
         74 if race == "same_entry" else 73),
    ]
    barrier = Barrier(2)

    def acknowledge_once(values):
        with Session(operations) as session:
            connection = session.connection()
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            synchronized = False

            @event.listens_for(connection, "after_cursor_execute")
            def synchronize_first_read(conn, cursor, statement, parameters, context, executemany):
                nonlocal synchronized
                if not synchronized and "FROM waitlist_operations" in statement:
                    synchronized = True
                    barrier.wait(timeout=10)

            try:
                return 200, acknowledge_queue_offer(session, *values)
            except HTTPException as error:
                return error.status_code, error.detail

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(acknowledge_once, requests))

    if race == "identical":
        assert results[0] == results[1] and results[0][0] == 200
    elif race == "identical_conflict":
        assert results[0] == results[1] and results[0][0] == 409
    else:
        assert sorted(status for status, _ in results) == [200, 409]
        assert next(body for status, body in results if status == 409)["code"] == "OPERATION_CONFLICT"
    with Session(operations) as session:
        saved = list(session.scalars(select(WaitlistOperation).where(
            WaitlistOperation.operation_type == "ACKNOWLEDGE",
        )))
        assert len(saved) == (1 if race.startswith("identical") else 2)
        assert sum(row.http_status == 200 for row in saved) == (0 if race == "identical_conflict" else 1)
        if race == "same_offer":
            assert sorted(session.scalars(select(WaitlistEntry.status))) == ["OFFERED", "WAITING"]


def test_concurrent_leave_and_acknowledgment_never_restore_cancelled_entry(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    barrier = Barrier(2)

    def run(action):
        barrier.wait(timeout=10)
        with Session(operations) as session:
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            if action == "leave":
                leave_waitlist(session, 1, first_id, decide_offer_leave=lambda _: "LEAVE_RECORDED")
                return None
            try:
                acknowledge_queue_offer(session, operation_id, first_id, 73)
                return 200
            except HTTPException as error:
                assert error.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        result, _ = list(executor.map(run, ("acknowledge", "leave")))

    with Session(operations) as session:
        assert session.get(WaitlistEntry, first_id).status == "CANCELLED"
        assert session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)).http_status == result


def test_locked_entry_returns_retryable_error_without_saving_acknowledgment(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    with Session(operations) as holder:
        get_entry_for_update(holder, first_id)
        with Session(operations) as contender:
            contender.execute(text("SET LOCAL lock_timeout = '100ms'"))
            with pytest.raises(HTTPException) as error:
                acknowledge_queue_offer(contender, operation_id, first_id, 73)
            assert error.value.status_code == 503
            assert error.value.detail["code"] == "WAITLIST_STORAGE_UNAVAILABLE"
            assert error.value.detail["retryable"] is True
            assert error.value.headers["Retry-After"] == "5"
            assert contender.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)) is None

    assert acknowledge(operations, operation_id, first_id)["status"] == "OFFERED"


def test_connection_failure_rolls_back_entry_and_acknowledgment_together(operations):
    first_id, _ = seed_waiters(operations)
    operation_id = uuid4()
    select_candidate(operations, operation_id=operation_id)
    with Session(operations) as session:
        victim_pid = session.scalar(text("SELECT pg_backend_pid()"))

        @event.listens_for(session, "before_commit", once=True)
        def disconnect_before_commit(current_session):
            with operations.connect().execution_options(isolation_level="AUTOCOMMIT") as killer:
                assert killer.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": victim_pid})

        with pytest.raises(HTTPException) as error:
            acknowledge_queue_offer(session, operation_id, first_id, 73)

        assert error.value.status_code == 503
        assert error.value.detail["code"] == "WAITLIST_STORAGE_UNAVAILABLE"
    with Session(operations) as session:
        assert session.get(WaitlistEntry, first_id).status == "WAITING"
        assert session.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)) is None
        assert session.get(WaitlistOperation, ("SELECT", operation_id)) is not None
    assert acknowledge(operations, operation_id, first_id)["status"] == "OFFERED"
