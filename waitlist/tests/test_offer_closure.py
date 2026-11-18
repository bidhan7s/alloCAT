"""Terminal receiver persistence, immutable bindings and competing entry decisions."""
# ruff: noqa: F811 -- pytest's imported shared fixture

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.claim_service import record_claim
from app.internal_service import acknowledge_queue_offer
from app.models import WaitlistEntry, WaitlistOperation
from app.offer_closure_service import close_offer, read_offer_state
from app.service import leave_waitlist
from test_claim_coordination import offered, operations  # noqa: F401
from test_internal_selection import stored_entries
from test_storage import storage_database  # noqa: F401


def receive(offered, outcome="EXPIRED", **changes):
    engine, operation_id, entry_id = offered
    with Session(engine) as db:
        return close_offer(db, **{**dict(operation_id=operation_id, entry_id=entry_id,
                                        offer_id=73, outcome=outcome), **changes})


def state(offered, **changes):
    engine, operation_id, entry_id = offered
    with Session(engine) as db:
        return read_offer_state(db, **{**dict(operation_id=operation_id, entry_id=entry_id,
                                             offer_id=73), **changes})


def set_status(offered, status):
    engine, _, entry_id = offered
    with Session(engine) as db:
        db.get(WaitlistEntry, entry_id).status = status
        db.commit()


@pytest.mark.parametrize("outcome,target", [
    ("DECLINED", "CANCELLED"), ("LEFT", "CANCELLED"),
    ("EXPIRED", "OFFER_EXPIRED"), ("INVALIDATED", "OFFER_EXPIRED"),
])
def test_closure_commits_and_replays_without_rewriting_history(offered, outcome, target):
    engine, operation_id, entry_id = offered
    history, before = operations(engine), stored_entries(engine)
    result = receive(offered, outcome)
    after = stored_entries(engine)
    assert result == {"operationId": str(operation_id), "entryId": str(entry_id),
                      "offerId": "73", "outcome": outcome, "status": target}
    assert after[0].status == target and after[0].created_at == before[0].created_at
    assert after[0].updated_at >= before[0].updated_at
    assert after[1:] == before[1:]
    assert receive(offered, outcome) == result  # fresh session represents a restarted receiver
    assert stored_entries(engine) == after and operations(engine) == history
    with Session(engine) as db:
        assert acknowledge_queue_offer(db, operation_id, entry_id, 73)["status"] == "OFFERED"
    assert operations(engine) == history


@pytest.mark.parametrize("outcome", ["EXPIRED", "INVALIDATED", "DECLINED", "LEFT"])
def test_cancelled_entry_stays_cancelled_on_terminal_delivery(offered, outcome):
    engine, _, _ = offered
    set_status(offered, "CANCELLED")
    before = stored_entries(engine), operations(engine)
    assert receive(offered, outcome)["status"] == "CANCELLED"
    assert (stored_entries(engine), operations(engine)) == before


@pytest.mark.parametrize("status,outcome", [
    (status, outcome) for status in ("CLAIMED", "WAITING")
    for outcome in ("DECLINED", "LEFT", "EXPIRED", "INVALIDATED")
] + [("OFFER_EXPIRED", "DECLINED"), ("OFFER_EXPIRED", "LEFT")])
def test_incompatible_state_is_never_overwritten(offered, status, outcome):
    engine, _, _ = offered
    set_status(offered, status)
    before = stored_entries(engine), operations(engine)
    with pytest.raises(HTTPException) as error:
        receive(offered, outcome)
    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert (stored_entries(engine), operations(engine)) == before


@pytest.mark.parametrize("action", [receive, state])
@pytest.mark.parametrize("changes", [
    {"operation_id": uuid4()}, {"entry_id": 999}, {"offer_id": 74},
])
def test_changed_binding_is_a_conflict_without_mutation(offered, action, changes):
    engine, _, _ = offered
    before = stored_entries(engine), operations(engine)
    with pytest.raises(HTTPException) as error:
        action(offered, **changes)
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert (stored_entries(engine), operations(engine)) == before


@pytest.mark.parametrize("action", [receive, state])
@pytest.mark.parametrize("field", ["user_id", "resource_id", "desired_start", "desired_end"])
def test_original_owner_and_exact_queue_are_required(offered, action, field):
    engine, _, entry_id = offered
    with Session(engine) as db:
        entry = db.get(WaitlistEntry, entry_id)
        value = getattr(entry, field)
        setattr(entry, field, value + (timedelta(minutes=1) if field.startswith("desired") else 99))
        db.commit()
    before = stored_entries(engine), operations(engine)
    with pytest.raises(HTTPException) as error:
        action(offered)
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert (stored_entries(engine), operations(engine)) == before


@pytest.mark.parametrize("action", [receive, state])
@pytest.mark.parametrize("missing", ["SELECT", "ACKNOWLEDGE"])
def test_missing_history_cannot_invent_an_acknowledgment(offered, action, missing):
    engine, operation_id, _ = offered
    with Session(engine) as db:
        db.delete(db.get(WaitlistOperation, (missing, operation_id)))
        db.commit()
    before = stored_entries(engine), operations(engine)
    with pytest.raises(HTTPException) as error:
        action(offered)
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert (stored_entries(engine), operations(engine)) == before


@pytest.mark.parametrize("status", ["OFFERED", "CLAIMED", "CANCELLED", "OFFER_EXPIRED", "WAITING"])
def test_state_read_is_current_and_never_mutates_storage(offered, status):
    engine, operation_id, entry_id = offered
    set_status(offered, status)
    before = stored_entries(engine), operations(engine)
    if status == "WAITING":
        with pytest.raises(HTTPException) as error:
            state(offered)
        assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    else:
        assert state(offered) == {"operationId": str(operation_id), "entryId": str(entry_id),
                                  "offerId": "73", "status": status}
    assert (stored_entries(engine), operations(engine)) == before


def test_failed_commit_rolls_back_before_retry(offered):
    engine, operation_id, entry_id = offered
    before = stored_entries(engine), operations(engine)
    with Session(engine) as db:
        @event.listens_for(db, "before_commit", once=True)
        def interrupt(_):
            raise RuntimeError("Interrupted transaction")
        with pytest.raises(RuntimeError):
            close_offer(db, operation_id, entry_id, 73, "EXPIRED")
        assert not db.in_transaction()
    assert (stored_entries(engine), operations(engine)) == before
    assert receive(offered)["status"] == "OFFER_EXPIRED"


@pytest.mark.parametrize("competitor", ["claim", "leave", "duplicate"])
def test_concurrent_receivers_serialize_on_entry(offered, competitor):
    engine, operation_id, entry_id = offered
    barrier = Barrier(2)
    history = operations(engine)

    def run(which):
        barrier.wait(timeout=5)
        with Session(engine) as db:
            try:
                if which == "close" or competitor == "duplicate":
                    return close_offer(db, operation_id, entry_id, 73, "EXPIRED")["status"]
                if competitor == "claim":
                    return record_claim(db, operation_id, entry_id, 73)["status"]
                return leave_waitlist(db, 1, entry_id, decide_offer_leave=lambda _: "CLOSED").status
            except HTTPException as exc:
                assert exc.status_code == 409
                return exc.detail["code"]

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, ["close", "other"]))
    with Session(engine) as db:
        final = db.get(WaitlistEntry, entry_id).status
    assert final in ("CLAIMED", "CANCELLED", "OFFER_EXPIRED")
    if competitor == "claim":
        assert sorted(results) == sorted([final, "WAITLIST_ENTRY_NOT_ACTIVE"])
    if competitor == "leave":
        assert results == ["CANCELLED", "CANCELLED"] if final == "CANCELLED" else (
            sorted(results) == sorted(["OFFER_EXPIRED", "WAITLIST_ENTRY_NOT_ACTIVE"])
        )
    if competitor == "duplicate":
        assert results == ["OFFER_EXPIRED", "OFFER_EXPIRED"]
    assert operations(engine) == history
