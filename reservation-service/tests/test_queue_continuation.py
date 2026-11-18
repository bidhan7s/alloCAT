"""Continuation after verified terminal receipt reuses the protected queue flow."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import httpx
import pytest
from fastapi import HTTPException

from app.modules.reservations import queue_processing as processing
from app.modules.reservations.queue_processing import run_queue_cleanup_pass
from test_offer_claims import claim
from test_terminal_delivery import close, deliver
from test_queue_processing import END, NOW, START, run, seed_counted, snapshot
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine


@pytest.fixture
def pending(context):
    run(context)
    context.candidates = [(42, 7), (43, 8), (44, 9)]
    return snapshot(context)[2][0].id


def receipt(context):
    def handler(request):
        import json
        body = json.loads(request.content)
        status = "CANCELLED" if body["outcome"] in ("DECLINED", "LEFT") else "OFFER_EXPIRED"
        return httpx.Response(200, json={**body, "status": status})
    deliver(context, handler)


@pytest.mark.parametrize("outcome", ["DECLINED", "EXPIRED", "LEFT", "INVALIDATED"])
def test_done_terminal_offer_advances_original_queue_once(context, pending, outcome):
    close(context, pending, outcome)
    before = snapshot(context)
    count = len(context.calls)
    run(context)
    assert len(context.calls) == count and len(snapshot(context)[1]) == 1
    receipt(context)
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "COMPLETED" and len(attempts) == len(offers) == 2
    assert attempts[0].status == "ACKNOWLEDGED" and attempts[0].reconciliation_status == "DONE"
    assert attempts[0].finished_at == before[1][0].finished_at
    assert offers[0].status == before[2][0].status and offers[0].closed_at == before[2][0].closed_at
    assert attempts[1].operation_id != attempts[0].operation_id
    assert attempts[1].attempt_number == 2 and attempts[1].excluded_entry_ids == [42]
    assert offers[1].waitlist_entry_id == 43 and offers[1].status == "PENDING"
    assert (offers[1].resource_id, offers[1].queue_start, offers[1].queue_end) == (12, START, END)
    assert len(holds) == 1 and holds[0].offer_id == offers[1].id
    requests = [(path, body) for path, body in context.calls[count:] if path.endswith(("/select", "/acknowledge"))]
    assert [path.rsplit("/", 1)[-1] for path, _ in requests] == ["select", "acknowledge"]
    assert all(body["operationId"] == str(attempts[1].operation_id) for _, body in requests)
    run(context)
    receipt(context)
    assert len(snapshot(context)[1]) == 2


def test_restart_after_preparing_attempt_reuses_uuid(context, pending):
    close(context, pending, "DECLINED")
    receipt(context)
    prepared = processing._prepare(context.operation_id, context.factory, lambda: NOW)
    assert prepared.status == "PREPARED"
    assert processing._prepare(context.operation_id, context.factory, lambda: NOW).attempt_id == prepared.attempt_id
    run(context)
    assert snapshot(context)[1][1].operation_id == prepared.attempt_id
    assert len(snapshot(context)[1]) == 2


def test_lost_selection_response_replays_new_attempt(context, pending):
    close(context, pending, "DECLINED")
    receipt(context)
    def lost(request, body):
        context.hooks.clear()
        raise httpx.ReadTimeout("Lost selection response", request=request)
    context.hooks["/api/v1/internal/waitlists/select"] = lost
    with pytest.raises(HTTPException):
        run(context)
    prepared_id = snapshot(context)[1][1].operation_id
    run(context)
    assert len(snapshot(context)[1]) == 2 and snapshot(context)[1][1].operation_id == prepared_id


def test_repeated_terminal_offers_accumulate_exclusions(context, pending):
    close(context, pending, "DECLINED")
    receipt(context)
    run(context)
    next_offer = snapshot(context)[2][1]
    # The second recipient owns their offer; use the public service's owner input.
    from app.modules.reservations.offer_declines import decline_offer
    with context.factory() as db:
        decline_offer(db, 8, next_offer.id, clock=lambda: NOW)
    receipt(context)
    run(context)
    _, attempts, offers, holds = snapshot(context)
    assert len(attempts) == 3 and attempts[2].excluded_entry_ids == [42, 43]
    assert offers[2].waitlist_entry_id == 44 and holds[0].offer_id == offers[2].id


def test_empty_queue_releases_processing_protection(context, pending):
    close(context, pending, "DECLINED")
    receipt(context)
    context.candidates = [(42, 7)]
    run(context)
    operation, attempts, offers, holds = snapshot(context)
    assert operation.status == "CLOSED" and operation.close_reason == "QUEUE_EXHAUSTED"
    assert attempts[1].status == "EMPTY" and len(offers) == 1 and holds == []


@pytest.mark.parametrize("now,expected", [
    (END - timedelta(minutes=15), "COMPLETED"),
    (END - timedelta(minutes=15) + timedelta(microseconds=1), "CLOSED"),
    (END, "CLOSED"),
])
def test_time_is_rechecked_before_continuation(context, pending, now, expected):
    close(context, pending, "DECLINED")
    receipt(context)
    context.now = now
    run(context)
    operation, attempts, _, holds = snapshot(context)
    assert operation.status == expected
    assert len(attempts) == (2 if expected == "COMPLETED" else 1)
    assert len(holds) == (1 if expected == "COMPLETED" else 0)


def test_late_delivery_never_reopens_closed_operation(context, pending):
    close(context, pending, "DECLINED")
    run_queue_cleanup_pass(context.factory, clock=lambda: END)
    receipt(context)
    run(context)
    operation, attempts, _, holds = snapshot(context)
    assert operation.status == "CLOSED" and operation.finished_at == END
    assert attempts[0].reconciliation_status == "DONE" and len(attempts) == 1 and holds == []


def test_next_recipient_eligibility_is_rechecked(context, pending):
    close(context, pending, "DECLINED")
    receipt(context)
    seed_counted(context, 2)
    context.candidates = [(42, 7), (43, 7), (44, 8)]
    run(context)
    _, attempts, offers, _ = snapshot(context)
    assert attempts[1].status == "SKIPPED" and attempts[1].result_code == "CAP_REACHED"
    assert offers[1].waitlist_entry_id == 44


def test_accepted_offer_never_advances_after_claim_delivery(context, pending):
    claim(context, pending)
    from app.models import QueueSelectionAttempt
    with context.factory() as db:
        db.get(QueueSelectionAttempt, snapshot(context)[1][0].operation_id).reconciliation_status = "DONE"
        db.commit()
    run(context)
    assert len(snapshot(context)[1]) == len(snapshot(context)[2]) == 1


def test_concurrent_preparation_creates_one_continuation(context, pending):
    close(context, pending, "DECLINED")
    receipt(context)
    barrier = Barrier(2)
    def prepare(_index):
        barrier.wait(timeout=10)
        return processing._prepare(context.operation_id, context.factory, lambda: NOW)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(prepare, range(2)))
    assert results[0].attempt_id == results[1].attempt_id
    assert len(snapshot(context)[1]) == 2
    run(context)
    assert len(snapshot(context)[2]) == 2
