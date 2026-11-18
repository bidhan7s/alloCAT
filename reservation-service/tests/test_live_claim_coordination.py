"""Real Backend, Reservation and Waitlist HTTP for SCRUM-100's peer contract."""
# ruff: noqa: F811 -- pytest's imported live-service fixture

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Offer, QueueSelectionAttempt, Reservation, ResourceAllocation
from app.modules.reservations.claim_delivery import run_claim_delivery_pass
from test_live_offer_flow import SERVICE, live_flow, ready, remote, stop  # noqa: F401


def accepted_rows(state):
    with Session(state.reservation) as db:
        return list(db.scalars(select(Reservation).where(Reservation.offer_id.is_not(None))))


def assert_delivery(state, offer, expected):
    with Session(state.reservation) as db:
        assert db.get(QueueSelectionAttempt, offer.selection_operation_id).reconciliation_status == expected


def deliver_from_new_process(state):
    code = """
import httpx
from app.core.config import Settings
from app.core.db import SessionLocal
from app.modules.reservations.claim_delivery import run_claim_delivery_pass
with httpx.Client(trust_env=False) as client:
    run_claim_delivery_pass(SessionLocal, client, Settings())
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=SERVICE,
                            env=state.reservation_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("winner", ["claim", "leave", "race"])
def test_real_claim_leave_winners_and_recovery(live_flow, winner):
    state = live_flow
    assert state.run()[0] == 0
    _, _, offer = ready(state)
    state.start_reservation()
    token = state.students[1][1]
    headers = {"Authorization": "Bearer " + token}
    claim_url = f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim"
    leave_url = f"{state.waitlist_origin}/api/v1/waitlists/{offer.waitlist_entry_id}"
    with httpx.Client(trust_env=False, timeout=10) as client:
        # A different owner cannot claim or leave this student's entry.
        stranger = {"Authorization": "Bearer " + state.students[2][1]}
        assert client.post(claim_url, headers=stranger).status_code == 404
        assert client.delete(leave_url, headers=stranger).status_code == 404
        if winner == "claim":
            accepted = client.post(claim_url, headers=headers)
            assert accepted.status_code == 200, accepted.text
            assert_delivery(state, offer, "REQUIRED")

            def lose_claim_response(response):
                if response.request.url.path.endswith("/waitlists/claim"):
                    assert response.status_code == 200
                    response.read()
                    raise httpx.ReadTimeout("Simulated response lost after receiver commit",
                                            request=response.request)

            with httpx.Client(trust_env=False, event_hooks={"response": [lose_claim_response]}) as delivery:
                run_claim_delivery_pass(lambda: Session(state.reservation), delivery, state.settings)
            assert remote(state)[0][0].status == "CLAIMED"
            assert_delivery(state, offer, "REQUIRED")
            # Recover without another public claim, using fresh peer and worker processes.
            stop(state.waitlist_process)
            state.restart_waitlist()
            deliver_from_new_process(state)
            assert_delivery(state, offer, "DONE")
            left = client.delete(leave_url, headers=headers)
            assert left.status_code == 409
            replay = client.post(claim_url, headers=headers)
            assert replay.status_code == 200 and replay.json() == accepted.json()
        elif winner == "leave":
            # Simulate a crash/lost decision response before Waitlist's final write.
            decision = client.post(
                f"{state.reservation_origin}/api/v1/internal/offers/{offer.id}/leave",
                headers={"Authorization": "Service " + state.reservation_env["RESERVATION_INTERNAL_TOKEN"]},
                json={"operationId": str(offer.selection_operation_id),
                      "entryId": str(offer.waitlist_entry_id), "userId": str(offer.user_id)},
            )
            assert decision.status_code == 200 and decision.json()["outcome"] == "LEAVE_RECORDED"
            assert remote(state)[0][0].status == "OFFERED"
            rejected = client.post(claim_url, headers=headers)
            assert rejected.status_code == 409
            assert rejected.json()["detail"]["code"] == "WAITLIST_ENTRY_NOT_ACTIVE"
            stop(state.waitlist_process)
            state.restart_waitlist()
            left = client.delete(leave_url, headers=headers)
            assert left.status_code == 200 and left.json()["status"] == "CANCELLED"
            assert client.delete(leave_url, headers=headers).json() == left.json()
        else:
            barrier = Barrier(2)
            def request(method, url):
                with httpx.Client(trust_env=False, timeout=10) as contender:
                    barrier.wait(timeout=5)
                    return contender.request(method, url, headers=headers)
            with ThreadPoolExecutor(2) as pool:
                claim_future = pool.submit(request, "POST", claim_url)
                leave_future = pool.submit(request, "DELETE", leave_url)
                accepted, left = claim_future.result(timeout=15), leave_future.result(timeout=15)
            assert sorted([accepted.status_code, left.status_code]) == [200, 409]
            deliver_from_new_process(state)

    rows = accepted_rows(state)
    with Session(state.reservation) as db:
        saved_offer = db.get(Offer, offer.id)
        live_hold = db.scalar(select(ResourceAllocation).where(ResourceAllocation.released_at.is_(None)))
        if rows:
            assert len(rows) == 1 and saved_offer.status == "CLAIMED"
            assert saved_offer.leave_requested_at is None
            assert live_hold.reservation_id == rows[0].id and live_hold.offer_id is None
            assert remote(state)[0][0].status == "CLAIMED"
        else:
            # Pending-hold cleanup and queue advancement remain SCRUM-89's task.
            assert saved_offer.status == "PENDING" and saved_offer.leave_requested_at is not None
            assert live_hold.offer_id == offer.id and live_hold.reservation_id is None
            assert remote(state)[0][0].status == "CANCELLED"
