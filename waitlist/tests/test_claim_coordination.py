"""Waitlist claim/leave persistence, correlation and lock boundaries."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.claim_service import record_claim
from app.config import Settings
from app.internal_service import acknowledge_queue_offer
from app.models import WaitlistEntry, WaitlistOperation
from app.offer_client import request_offer_leave
from app.service import leave_waitlist
from test_internal_selection import seed_waiters, select_candidate, stored_entries
from test_storage import storage_database  # noqa: F401


@pytest.fixture
def offered(storage_database):  # noqa: F811
    engine, _ = storage_database
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE waitlist_operations, waitlist_entries RESTART IDENTITY"))
    first_id, _ = seed_waiters(engine)
    operation_id = uuid4()
    select_candidate(engine, operation_id=operation_id)
    with Session(engine) as db:
        acknowledge_queue_offer(db, operation_id, first_id, 73)
    return engine, operation_id, first_id


def operations(engine):
    with engine.connect() as connection:
        return connection.execute(select(WaitlistOperation.__table__)).all()


def claim(offered, **changes):
    engine, operation_id, entry_id = offered
    with Session(engine) as db:
        return record_claim(db, **{**dict(operation_id=operation_id, entry_id=entry_id,
                                         offer_id=73), **changes})


def test_claim_replays_after_restart_without_changing_acknowledgment(offered):
    engine, operation_id, entry_id = offered
    history = operations(engine)
    before = stored_entries(engine)
    result = claim(offered)
    after = stored_entries(engine)
    assert claim(offered) == result
    assert result == {"operationId": str(operation_id), "entryId": str(entry_id),
                      "offerId": "73", "status": "CLAIMED"}
    assert stored_entries(engine) == after
    assert operations(engine) == history
    assert after[0].created_at == before[0].created_at
    with Session(engine) as db:
        original = db.get(WaitlistOperation, ("ACKNOWLEDGE", operation_id)).response_payload
        assert acknowledge_queue_offer(db, operation_id, entry_id, 73) == original


@pytest.mark.parametrize("changes", [{"operation_id": uuid4()}, {"entry_id": 999}, {"offer_id": 74}])
def test_claim_rejects_changed_binding_without_mutation(offered, changes):
    engine, _, _ = offered
    before = stored_entries(engine), operations(engine)
    with pytest.raises(HTTPException) as error:
        claim(offered, **changes)
    assert error.value.detail["code"] == "OPERATION_CONFLICT"
    assert (stored_entries(engine), operations(engine)) == before


@pytest.mark.parametrize("field,value", [("user_id", 99), ("resource_id", 99)])
def test_claim_rejects_entry_that_no_longer_matches_saved_selection(offered, field, value):
    engine, _, entry_id = offered
    with Session(engine) as db:
        setattr(db.get(WaitlistEntry, entry_id), field, value)
        db.commit()
    with pytest.raises(HTTPException) as error:
        claim(offered)
    assert error.value.detail["code"] == "OPERATION_CONFLICT"


@pytest.mark.parametrize("status", ["CANCELLED", "OFFER_EXPIRED", "WAITING"])
def test_claim_never_resurrects_an_inactive_entry(offered, status):
    engine, _, entry_id = offered
    with Session(engine) as db:
        db.get(WaitlistEntry, entry_id).status = status
        db.commit()
    with pytest.raises(HTTPException) as error:
        claim(offered)
    assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
    with Session(engine) as db:
        assert db.get(WaitlistEntry, entry_id).status == status


@pytest.mark.parametrize("outcome", ["LEAVE_RECORDED", "CLOSED", "CLAIMED"])
def test_offered_leave_calls_peer_without_any_local_transaction_and_commits_repair(offered, outcome):
    engine, _, entry_id = offered
    history = operations(engine)
    with Session(engine) as db:
        def decide(binding):
            assert not db.in_transaction()
            with Session(engine) as probe:
                probe.execute(text("SELECT id FROM waitlist_entries WHERE id=:id FOR UPDATE NOWAIT"),
                              {"id": entry_id})
            assert binding.user_id == 1 and binding.offer_id == 73
            return outcome
        if outcome == "CLAIMED":
            with pytest.raises(HTTPException) as error:
                leave_waitlist(db, 1, entry_id, decide_offer_leave=decide)
            assert error.value.detail["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
        else:
            assert leave_waitlist(db, 1, entry_id, decide_offer_leave=decide).status == "CANCELLED"
    assert operations(engine) == history
    with Session(engine) as db:
        assert db.get(WaitlistEntry, entry_id).status == (
            "CLAIMED" if outcome == "CLAIMED" else "CANCELLED"
        )


def test_offered_leave_never_uses_the_old_shortcut(offered):
    engine, _, entry_id = offered
    before = stored_entries(engine)
    with Session(engine) as db, pytest.raises(HTTPException) as error:
        leave_waitlist(db, 1, entry_id)
    assert error.value.status_code == 503 and error.value.detail["retryable"]
    assert stored_entries(engine) == before


def test_failed_claim_commit_is_retryable_without_changing_history(offered):
    engine, operation_id, entry_id = offered
    before = stored_entries(engine), operations(engine)
    with Session(engine) as db:
        @event.listens_for(db, "before_commit", once=True)
        def fail(_):
            raise RuntimeError("Interrupted commit")
        with pytest.raises(RuntimeError):
            record_claim(db, operation_id, entry_id, 73)
    assert (stored_entries(engine), operations(engine)) == before
    assert claim(offered)["status"] == "CLAIMED"


def test_duplicate_concurrent_claim_deliveries_converge(offered):
    barrier = Barrier(2)
    def deliver(_):
        barrier.wait(timeout=5)
        return claim(offered)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(deliver, range(2)))
    assert results[0] == results[1] and results[0]["status"] == "CLAIMED"


@pytest.mark.parametrize("failure", ["timeout", "wrong_tuple", "redirect", "credential", "bad_json"])
def test_failed_remote_leave_keeps_entry_offered_and_retryable(offered, failure):
    engine, _, entry_id = offered
    settings = Settings(_env_file=None, reservation_internal_token="reservation-test-" + "r" * 32)
    before = stored_entries(engine)
    def handler(request):
        assert request.headers["Authorization"] == "Service " + settings.reservation_internal_token.get_secret_value()
        if failure == "timeout":
            raise httpx.ReadTimeout("lost response", request=request)
        if failure == "bad_json":
            return httpx.Response(200, text="invalid")
        if failure == "wrong_tuple":
            return httpx.Response(200, json={"operationId": str(uuid4()), "entryId": str(entry_id),
                                            "offerId": "73", "outcome": "LEAVE_RECORDED"})
        return httpx.Response(307 if failure == "redirect" else 401, json={})
    with Session(engine) as db, httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPException) as error:
            leave_waitlist(db, 1, entry_id, decide_offer_leave=lambda binding: request_offer_leave(
                binding, client, settings,
            ))
        assert error.value.status_code == 503 and error.value.detail["retryable"]
    assert stored_entries(engine) == before
