"""SCRUM-89 callers with real Waitlist receivers and PostgreSQL.

Run with both PRs present. The SCRUM-100-only tree has no terminal delivery caller.
"""
# ruff: noqa: F811 -- pytest's imported live-service fixture

import subprocess
import sys
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

pytest.importorskip(
    "app.modules.reservations.terminal_delivery",
    reason="Include SCRUM-89 to verify its callers against the SCRUM-100 receiver",
)

from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt, Reservation
from app.models import ResourceAllocation
from app.modules.reservations.offer_cleanup import cleanup_pending_offer
from app.modules.reservations.offer_closure import close_pending_offer
from app.modules.reservations.retained_offers import reconcile_retained_offers
from app.modules.reservations.terminal_delivery import run_terminal_delivery_pass
from test_live_offer_flow import SERVICE, live_flow, local, ready, remote, stop  # noqa: F401


def delivery_status(state, offer):
    with Session(state.reservation) as db:
        return db.get(QueueSelectionAttempt, offer.selection_operation_id).reconciliation_status


def finish_from_restarted_worker(state):
    code = """
import httpx
from app.core.config import Settings
from app.core.db import SessionLocal
from app.modules.reservations.terminal_delivery import run_terminal_delivery_pass
with httpx.Client(trust_env=False) as client:
    run_terminal_delivery_pass(SessionLocal, client, Settings())
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=SERVICE, env=state.reservation_env,
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("outcome,target", [
    ("DECLINED", "CANCELLED"), ("EXPIRED", "OFFER_EXPIRED"),
    ("LEFT", "CANCELLED"), ("INVALIDATED", "OFFER_EXPIRED"),
])
def test_real_terminal_delivery_loss_restart_and_queue_continuation(live_flow, outcome, target):
    state = live_flow
    assert state.run()[0] == 0
    _, _, offer = ready(state)
    history = remote(state)[1]
    state.start_reservation()
    def factory():
        return Session(state.reservation)
    with httpx.Client(trust_env=False, timeout=10) as client:
        url = f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}"
        if outcome == "DECLINED":
            response = client.post(url + "/decline", headers={
                "Authorization": "Bearer " + state.students[1][1],
            })
            assert response.status_code == 200, response.text
        elif outcome == "EXPIRED":
            assert cleanup_pending_offer(offer.id, factory, lambda: offer.expires_at)
        elif outcome == "LEFT":
            response = client.post(
                f"{state.reservation_origin}/api/v1/internal/offers/{offer.id}/leave",
                headers={"Authorization": "Service " + state.reservation_env["RESERVATION_INTERNAL_TOKEN"]},
                json={"operationId": str(offer.selection_operation_id),
                      "entryId": str(offer.waitlist_entry_id), "userId": str(offer.user_id)},
            )
            assert response.status_code == 200, response.text
            # No public leave retry: worker repairs the still-OFFERED entry.
            assert remote(state)[0][0].status == "OFFERED"
            assert cleanup_pending_offer(offer.id, factory, lambda: datetime.now(UTC))
        else:
            with Session(state.reservation) as db, db.begin():
                operation = db.get(QueueProcessingOperation, state.operation_id)
                attempt = db.get(QueueSelectionAttempt, offer.selection_operation_id)
                saved = db.get(Offer, offer.id)
                close_pending_offer(db, operation, attempt, saved, datetime.now(UTC),
                                    status="INVALIDATED", close_reason="RESOURCE_INELIGIBLE")
        assert delivery_status(state, offer) == "REQUIRED"
        assert state.run()[0] == 0  # incomplete terminal delivery blocks another selection
        assert len(local(state)[2]) == 1

        def lose_committed_response(response):
            if response.request.url.path.endswith("/waitlists/close-offer"):
                assert response.status_code == 200, response.read()
                response.read()
                raise httpx.ReadTimeout("Lost response after receiver commit", request=response.request)

        with httpx.Client(trust_env=False, event_hooks={"response": [lose_committed_response]}) as delivery:
            run_terminal_delivery_pass(factory, delivery, state.settings)
        assert remote(state)[0][0].status == target
        assert delivery_status(state, offer) == "REQUIRED"
        with state.shared.connect() as db:
            terminal = db.execute(text("SELECT * FROM waitlist_entries WHERE id=:id"),
                                  {"id": offer.waitlist_entry_id}).one()
        stop(state.waitlist_process)
        state.restart_waitlist()
        finish_from_restarted_worker(state)
        assert delivery_status(state, offer) == "DONE"
        assert remote(state)[1] == history
        with state.shared.connect() as db:
            assert db.execute(text("SELECT * FROM waitlist_entries WHERE id=:id"),
                              {"id": offer.waitlist_entry_id}).one() == terminal

    assert state.run()[0] == 0
    attempts, offers, replacement = ready(state)
    assert len(attempts) == len(offers) == 2
    assert replacement.waitlist_entry_id == state.entries[1]
    assert replacement.selection_operation_id != offer.selection_operation_id
    assert (replacement.resource_id, replacement.queue_start, replacement.queue_end) == (
        offer.resource_id, offer.queue_start, offer.queue_end,
    )
    finish_from_restarted_worker(state)
    assert state.run()[0] == 0
    assert len(local(state)[2]) == 2


@pytest.mark.parametrize("retained", ["CANCELLED", "OFFER_EXPIRED", "CLAIMED"])
def test_real_retained_state_read_repairs_or_blocks_without_client_retry(live_flow, retained):
    state = live_flow
    assert state.run()[0] == 0
    _, _, offer = ready(state)
    with state.shared.begin() as db:
        db.execute(text("UPDATE waitlist_entries SET status=:status WHERE id=:id"),
                   {"status": retained, "id": offer.waitlist_entry_id})
    state.settings.reservation_claims_enabled = False
    with httpx.Client(trust_env=False) as client:
        result = reconcile_retained_offers(lambda: Session(state.reservation), client, state.settings)
    assert result.checked == 1
    with Session(state.reservation) as db:
        saved = db.get(Offer, offer.id)
        holds = list(db.scalars(select(ResourceAllocation).where(
            ResourceAllocation.released_at.is_(None), ResourceAllocation.offer_id == offer.id,
        )))
        assert not list(db.scalars(select(Reservation).where(Reservation.offer_id == offer.id)))
        if retained == "CLAIMED":
            assert result.unresolved == 1 and saved.status == "PENDING" and len(holds) == 1
        else:
            assert result.repaired == 1 and saved.status == "INVALIDATED" and not holds
            assert (saved.leave_requested_at is not None) == (retained == "CANCELLED")
    assert not state.settings.reservation_claims_enabled
    if retained != "CLAIMED":
        finish_from_restarted_worker(state)
        assert delivery_status(state, offer) == "DONE"
        assert remote(state)[0][0].status == retained


def test_real_claimed_capacity_survives_conflicting_closure(live_flow):
    state = live_flow
    assert state.run()[0] == 0
    _, _, offer = ready(state)
    state.start_reservation()
    with httpx.Client(trust_env=False, timeout=10) as client:
        response = client.post(
            f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim",
            headers={"Authorization": "Bearer " + state.students[1][1]},
        )
        assert response.status_code == 200, response.text
        reservation_id = int(response.json()["id"])
        from app.modules.reservations.claim_delivery import run_claim_delivery_pass
        run_claim_delivery_pass(lambda: Session(state.reservation), client, state.settings)
        before = remote(state)
        response = client.post(
            state.waitlist_origin + "/api/v1/internal/waitlists/close-offer",
            headers={"Authorization": "Service " + state.reservation_env["WAITLIST_INTERNAL_TOKEN"]},
            json={"operationId": str(offer.selection_operation_id),
                  "entryId": str(offer.waitlist_entry_id), "offerId": str(offer.id), "outcome": "EXPIRED"},
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
        assert remote(state) == before
    assert not cleanup_pending_offer(offer.id, lambda: Session(state.reservation), lambda: offer.expires_at)
    with Session(state.reservation) as db:
        holds = list(db.scalars(select(ResourceAllocation).where(
            ResourceAllocation.reservation_id == reservation_id,
            ResourceAllocation.released_at.is_(None),
        )))
        assert len(holds) == 1 and db.get(Offer, offer.id).status == "CLAIMED"
