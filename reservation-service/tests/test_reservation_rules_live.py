"""SCRUM-101: reservation rules across real APIs, replicas and PostgreSQL."""
# ruff: noqa: F811 -- reuse the existing isolated live-service fixture

import subprocess
import sys
import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import Barrier

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import (
    CheckIn, Offer, QueueProcessingOperation, QueueSelectionAttempt,
    Reservation, ResourceAllocation,
)
from app.modules.reservations.claim_delivery import run_claim_delivery_pass
from app.modules.reservations.queue_processing import run_queue_pass
from app.modules.reservations.offer_eligibility import has_offer_capacity
from test_live_offer_flow import (  # noqa: F401 -- imported pytest fixture
    SERVICE, free_port, live_flow, ready, remote, stop, wait_ready,
)


def headers(state, index=1):
    return {"Authorization": "Bearer " + state.students[index][1]}


def resource(state, *, kind="ROOM"):
    with state.shared.begin() as connection:
        return connection.scalar(text(
            "INSERT INTO resources (category, kind, name, location, capacity, equipment_type) "
            "VALUES ('scrum101', :kind, 'SCRUM-101 fixture', 'Test lab', :capacity, :equipment) "
            "RETURNING id"
        ), {"kind": kind, "capacity": 4 if kind == "ROOM" else None,
            "equipment": "laptop" if kind == "EQUIPMENT" else None})


def booking_body(resource_id):
    start = datetime.now(UTC) + timedelta(days=2)
    return {"resourceId": resource_id, "startTime": start.isoformat(),
            "endTime": (start + timedelta(hours=1)).isoformat()}


def snapshot(state):
    """Include immutable history and every allocation, including released ones."""
    with state.reservation.connect() as connection:
        return tuple(connection.execute(select(model.__table__).order_by(
            *model.__table__.primary_key.columns,
        )).all()
                     for model in (Reservation, ResourceAllocation, CheckIn, Offer,
                                   QueueProcessingOperation, QueueSelectionAttempt))


def promote(state, role):
    # Only the disposable fixture account is changed; keep its existing bearer.
    with state.shared.begin() as connection:
        connection.execute(text("UPDATE users SET role=:role WHERE id=:id"),
                           {"role": role, "id": state.students[1][0]})


@contextmanager
def replica(state, tmp_path, **environment):
    origin = f"http://127.0.0.1:{free_port()}"
    with (tmp_path / "scrum101-replica.log").open("w+") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
             "--port", origin.rsplit(":", 1)[1], "--no-access-log"], cwd=SERVICE,
            env={**state.reservation_env, **environment}, stdout=log, stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            wait_ready(process, origin)
            yield origin
        except BaseException:
            log.flush()
            log.seek(0)
            print(log.read()[-4000:])
            raise
        finally:
            stop(process)


def simultaneous(requests):
    barrier = Barrier(len(requests))

    def send(request):
        url, auth, body = request
        with httpx.Client(trust_env=False, timeout=15) as client:
            barrier.wait(timeout=5)
            return client.post(url, headers=auth, json=body)

    with ThreadPoolExecutor(len(requests)) as pool:
        return list(pool.map(send, requests))


def assert_allocations(state, user_id, expected):
    with Session(state.reservation) as db:
        rows = list(db.scalars(select(Reservation).where(
            Reservation.user_id == user_id,
            Reservation.status.in_(("CONFIRMED", "ACTIVE")),
            Reservation.end_time > datetime.now(UTC),
        )))
        assert len(rows) == expected
        for row in rows:
            assert row.allocation is not None and row.allocation.released_at is None
            assert (row.allocation.resource_id, row.allocation.start_time, row.allocation.end_time) == (
                row.resource_id, row.start_time, row.end_time,
            )
        # Independently query all owners, including offers and queue protection.
        assert db.scalar(text(
            "SELECT count(*) FROM resource_allocations a JOIN resource_allocations b "
            "ON a.id < b.id AND a.resource_id=b.resource_id "
            "AND a.released_at IS NULL AND b.released_at IS NULL "
            "AND tstzrange(a.start_time,a.end_time,'[)') && "
            "tstzrange(b.start_time,b.end_time,'[)')"
        )) == 0


@pytest.mark.parametrize("role", ["student", "administrator"])
@pytest.mark.parametrize("kind", ["ROOM", "EQUIPMENT"])
def test_direct_booking_and_offer_claim_share_last_place_across_processes(
    live_flow, tmp_path, role, kind,
):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    promote(state, role)
    state.start_reservation()
    with httpx.Client(trust_env=False, timeout=10) as client:
        first = client.post(state.reservation_origin + "/api/v1/reservations",
                            headers=headers(state), json=booking_body(resource(state)))
        assert first.status_code == 201, first.text
    candidate_resource = resource(state, kind=kind)
    with replica(state, tmp_path) as origin:
        claimed, booked = simultaneous([
            (f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim",
             headers(state), None),
            (origin + "/api/v1/reservations", headers(state), booking_body(candidate_resource)),
        ])
    assert sorted([claimed.status_code, booked.status_code]) == (
        [200, 409] if claimed.status_code == 200 else [201, 409]
    ), (claimed.text, booked.text)
    loser = booked if claimed.status_code == 200 else claimed
    assert loser.json()["detail"]["code"] == "RESERVATION_LIMIT_REACHED"
    assert_allocations(state, state.students[1][0], 2)
    with Session(state.reservation) as db:
        saved = db.get(Offer, offer.id)
        hold = db.scalar(select(ResourceAllocation).where(
            ResourceAllocation.resource_id == offer.resource_id,
            ResourceAllocation.released_at.is_(None),
        ))
        if claimed.status_code == 200:
            assert saved.status == "CLAIMED" and hold.offer_id is None
            assert str(hold.reservation_id) == claimed.json()["id"]
            assert db.scalar(select(Reservation.id).where(
                Reservation.resource_id == candidate_resource,
            )) is None
        else:
            assert saved.status == "PENDING" and saved.claimed_at is None
            assert hold.offer_id == offer.id and hold.reservation_id is None


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_concurrent_claim_retries_return_one_booking_at_cap(live_flow, tmp_path, role):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    promote(state, role)
    state.start_reservation()
    with httpx.Client(trust_env=False, timeout=10) as client:
        first = client.post(state.reservation_origin + "/api/v1/reservations",
                            headers=headers(state), json=booking_body(resource(state)))
        assert first.status_code == 201, first.text
    with replica(state, tmp_path) as origin:
        results = simultaneous([
            (f"{base}/api/v1/reservations/offers/{offer.id}/claim", headers(state), None)
            for base in (state.reservation_origin, origin)
        ])
    assert [response.status_code for response in results] == [200, 200]
    assert results[0].json() == results[1].json()
    before = snapshot(state)
    with httpx.Client(trust_env=False, timeout=10) as client:
        replay = client.post(f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim",
                             headers=headers(state))
        assert replay.status_code == 200 and replay.json() == results[0].json()
    assert snapshot(state) == before
    assert_allocations(state, state.students[1][0], 2)
    with Session(state.reservation) as db:
        assert len(list(db.scalars(select(Reservation).where(Reservation.offer_id == offer.id)))) == 1


@pytest.mark.parametrize("status", ["DISABLED", "MAINTENANCE", "RETIRED"])
def test_current_resource_status_blocks_claim_without_changing_hold(live_flow, status):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    state.start_reservation()
    with state.shared.begin() as connection:
        connection.execute(text("UPDATE resources SET status=:status WHERE id=:id"),
                           {"status": status, "id": offer.resource_id})
    before = snapshot(state)
    with httpx.Client(trust_env=False, timeout=10) as client:
        rejected = client.post(f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim",
                               headers=headers(state))
    assert rejected.status_code == 409 and rejected.json()["detail"]["code"] == "RESOURCE_UNAVAILABLE"
    assert snapshot(state) == before


def test_current_suspension_ownership_and_protected_overlap(live_flow):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    state.start_reservation()
    url = f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim"
    before = snapshot(state)
    with httpx.Client(trust_env=False, timeout=10) as client:
        stranger = client.post(url, headers=headers(state, 2))
        assert stranger.status_code == 404 and stranger.json()["detail"]["code"] == "OFFER_NOT_FOUND"
        overlapping = client.post(state.reservation_origin + "/api/v1/reservations",
                                  headers=headers(state, 2), json={
                                      "resourceId": offer.resource_id,
                                      "startTime": offer.start_time.isoformat(),
                                      "endTime": offer.end_time.isoformat(),
                                  })
        assert overlapping.status_code == 409
        assert overlapping.json()["detail"]["code"] == "RESERVATION_CONFLICT"
        with state.shared.begin() as connection:
            connection.execute(text("UPDATE users SET status='SUSPENDED' WHERE id=:id"),
                               {"id": state.students[1][0]})
        suspended = client.post(url, headers=headers(state))
        assert suspended.status_code == 401
        assert suspended.json()["detail"]["code"] == "INVALID_OR_INACTIVE_ACCOUNT"
    assert snapshot(state) == before


def test_internal_callers_cannot_use_human_or_other_service_credentials(live_flow):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    state.start_reservation()
    promote(state, "administrator")
    body = {"operationId": str(offer.selection_operation_id),
            "entryId": str(offer.waitlist_entry_id), "offerId": str(offer.id)}
    before, remote_before = snapshot(state), remote(state)
    backend = state.reservation_env["BACKEND_API_URL"]
    receivers = [
        ("GET", f"{backend}/api/v1/internal/users/{offer.user_id}", None,
         "BACKEND_INTERNAL_TOKEN"),
        ("POST", f"{state.waitlist_origin}/api/v1/internal/waitlists/claim", body,
         "WAITLIST_INTERNAL_TOKEN"),
        ("POST", f"{state.reservation_origin}/api/v1/internal/offers/{offer.id}/leave",
         {"operationId": body["operationId"], "entryId": body["entryId"],
          "userId": str(offer.user_id)}, "RESERVATION_INTERNAL_TOKEN"),
    ]
    with httpx.Client(trust_env=False, timeout=10) as client:
        for method, url, payload, credential in receivers:
            forbidden = [None, headers(state)["Authorization"], "Service wrong-credential"]
            forbidden.extend("Service " + state.reservation_env[key] for key in (
                "BACKEND_INTERNAL_TOKEN", "WAITLIST_INTERNAL_TOKEN", "RESERVATION_INTERNAL_TOKEN",
            ) if key != credential)
            for authorization in forbidden:
                response = client.request(method, url, json=payload, headers=(
                    {"Authorization": authorization} if authorization else {}
                ))
                assert response.status_code == 401, (url, response.text)
                assert response.headers["WWW-Authenticate"] == "Service"
                assert response.headers["Cache-Control"] == "no-store"
        for credential in ("BACKEND_INTERNAL_TOKEN", "WAITLIST_INTERNAL_TOKEN", "RESERVATION_INTERNAL_TOKEN"):
            response = client.post(
                f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim",
                headers={"Authorization": "Service " + state.reservation_env[credential]},
            )
            assert response.status_code == 401
        account = client.get(receivers[0][1], headers={
            "Authorization": "Service " + state.reservation_env["BACKEND_INTERNAL_TOKEN"],
        })
        assert account.status_code == 200
        assert account.json() == {"id": str(offer.user_id), "role": "administrator", "status": "ACTIVE"}
    assert snapshot(state) == before and remote(state) == remote_before


def test_unreachable_backend_returns_retryable_error_without_writes(live_flow, tmp_path):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    # Hold the loopback socket open without listening: no unrelated service can
    # occupy this address while the test exercises connection refusal.
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{unavailable.getsockname()[1]}"
        before = snapshot(state)
        with replica(state, tmp_path, BACKEND_API_URL=origin) as api:
            with httpx.Client(trust_env=False, timeout=10) as client:
                for path, body in (
                    ("", booking_body(resource(state))),
                    (f"/offers/{offer.id}/claim", None),
                ):
                    response = client.post(api + "/api/v1/reservations" + path,
                                           headers=headers(state), json=body)
                    assert response.status_code == 503, response.text
                    assert response.json()["detail"]["retryable"] is True
                    assert response.headers["Retry-After"] == "5"
                    assert "WWW-Authenticate" not in response.headers
        assert snapshot(state) == before


def test_rejected_background_credentials_preserve_selection_for_retry(live_flow):
    state = live_flow
    settings = state.settings.model_copy(update={
        "backend_internal_token": SecretStr("rejected-background-" + "x" * 32),
    })
    with httpx.Client(trust_env=False, timeout=10) as client:
        run_queue_pass(lambda: Session(state.reservation), client, settings,
                       cap_checker=has_offer_capacity)
    with Session(state.reservation) as db:
        operation = db.get(QueueProcessingOperation, state.operation_id)
        attempts = list(db.scalars(select(QueueSelectionAttempt)))
        assert operation.status == "PROCESSING" and len(attempts) == 1
        assert attempts[0].status == "SELECTED"
        assert db.scalar(select(Offer.id)) is None
        hold = db.scalar(select(ResourceAllocation).where(ResourceAllocation.released_at.is_(None)))
        assert hold.queue_operation_id == state.operation_id
        operation_id = attempts[0].operation_id
    assert state.run()[0] == 0
    attempts, _, _ = ready(state)
    assert len(attempts) == 1 and attempts[0].operation_id == operation_id


def test_waitlist_outage_after_claim_keeps_booking_and_recovers_without_public_retry(live_flow):
    state = live_flow
    assert state.run()[0] == 0
    offer = ready(state)[2]
    state.start_reservation()
    stop(state.waitlist_process)
    with httpx.Client(trust_env=False, timeout=10) as client:
        accepted = client.post(f"{state.reservation_origin}/api/v1/reservations/offers/{offer.id}/claim",
                               headers=headers(state))
        assert accepted.status_code == 200, accepted.text
        run_claim_delivery_pass(lambda: Session(state.reservation), client, state.settings)
    before = snapshot(state)
    with Session(state.reservation) as db:
        assert db.get(QueueSelectionAttempt, offer.selection_operation_id).reconciliation_status == "REQUIRED"
        assert db.get(Reservation, int(accepted.json()["id"])).allocation.released_at is None
    state.restart_waitlist()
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
    with Session(state.reservation) as db:
        assert db.get(QueueSelectionAttempt, offer.selection_operation_id).reconciliation_status == "DONE"
    # Only the claimed attempt's delivery status and update timestamp may change.
    after = snapshot(state)
    assert after[:-1] == before[:-1]
    expected_attempts = [dict(row._mapping) for row in before[-1]]
    actual_attempts = [dict(row._mapping) for row in after[-1]]
    for expected, actual in zip(expected_attempts, actual_attempts, strict=True):
        if expected["operation_id"] == offer.selection_operation_id:
            assert expected["reconciliation_status"] == "REQUIRED"
            assert actual["updated_at"] > expected["updated_at"]
            expected.update(reconciliation_status="DONE", updated_at=actual["updated_at"])
    assert actual_attempts == expected_attempts
    assert remote(state)[0][0].status == "CLAIMED"
    assert_allocations(state, state.students[1][0], 1)


def seed_current_booking(state, resource_id, *, start, end, room=True):
    with Session(state.reservation) as db:
        row = Reservation(
            user_id=state.students[1][0], resource_id=resource_id,
            start_time=start, end_time=end, status="CONFIRMED",
            checkin_deadline=start + timedelta(minutes=15) if room else None,
        )
        row.allocation = ResourceAllocation(resource_id=resource_id, start_time=start, end_time=end)
        db.add(row)
        db.commit()
        return row.id


def worker_pass(state, operation, as_of):
    assert operation in ("completion", "no_show")
    code = f"""
from datetime import datetime
from app.core.db import SessionLocal
from app.worker import run_{operation}_pass
print(run_{operation}_pass(datetime.fromisoformat({as_of.isoformat()!r}), SessionLocal))
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=SERVICE,
        env={**state.reservation_env, "BACKEND_API_URL": "http://127.0.0.1:1"},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return int(result.stdout.strip())


def test_completion_preserves_real_checkin_and_equipment_history_after_worker_restart(live_flow):
    state = live_flow
    state.start_reservation()
    start = datetime.now(UTC) - timedelta(minutes=5)
    end = start + timedelta(hours=1)
    room_id = resource(state)
    room = seed_current_booking(state, room_id, start=start, end=end)
    equipment = seed_current_booking(state, resource(state, kind="EQUIPMENT"),
                                     start=start, end=end, room=False)
    with httpx.Client(trust_env=False, timeout=10) as client:
        url = f"{state.reservation_origin}/api/v1/reservations/{room}/check-in"
        accepted = client.post(url, headers=headers(state), json={"qrPayload": f"room:{room_id}"})
        assert accepted.status_code == 200 and accepted.json()["status"] == "ACTIVE"
        before = snapshot(state)
        assert worker_pass(state, "completion", end - timedelta(microseconds=1)) == 0
        assert snapshot(state) == before
        assert worker_pass(state, "completion", end) == 2
        after = snapshot(state)
        assert worker_pass(state, "completion", end + timedelta(hours=1)) == 0
        assert snapshot(state) == after
        replay = client.post(url, headers=headers(state), json={"qrPayload": f"room:{room_id}"})
        assert replay.status_code == 200 and replay.json()["status"] == "COMPLETED"
        assert replay.json()["checkedInAt"] == accepted.json()["checkedInAt"]
    assert snapshot(state) == after
    assert before[2] == after[2] and before[4] == after[4]
    with Session(state.reservation) as db:
        for reservation_id in (room, equipment):
            row = db.get(Reservation, reservation_id)
            assert row.status == "COMPLETED"
            assert row.start_time == start and row.end_time == end
            assert row.completed_at == row.released_at == row.allocation.released_at == end
            assert row.cancelled_at is None and row.no_show_at is None
    assert_allocations(state, state.students[1][0], 0)


@pytest.mark.parametrize("checked_in", [False, True])
def test_checkin_and_release_boundary_preserve_one_winning_history(live_flow, checked_in):
    state = live_flow
    state.start_reservation()
    start = datetime.now(UTC) - timedelta(minutes=5 if checked_in else 16)
    end = start + timedelta(hours=1)
    deadline = start + timedelta(minutes=15)
    room_id = resource(state)
    reservation_id = seed_current_booking(state, room_id, start=start, end=end)
    before = snapshot(state)
    url = f"{state.reservation_origin}/api/v1/reservations/{reservation_id}/check-in"
    with httpx.Client(trust_env=False, timeout=10) as client:
        stranger = client.post(url, headers=headers(state, 2), json={"qrPayload": f"room:{room_id}"})
        assert stranger.status_code == 404
        mismatch = client.post(url, headers=headers(state), json={"qrPayload": f"room:{room_id + 1}"})
        assert mismatch.status_code == 409 and mismatch.json()["detail"]["code"] == "ROOM_QR_MISMATCH"
        assert snapshot(state) == before
        scanned = client.post(url, headers=headers(state), json={"qrPayload": f"room:{room_id}"})
        if checked_in:
            assert scanned.status_code == 200 and scanned.json()["status"] == "ACTIVE"
        else:
            assert scanned.status_code == 409
            assert scanned.json()["detail"]["code"] == "CHECKIN_WINDOW_CLOSED"
            assert snapshot(state) == before
        assert worker_pass(state, "no_show", deadline - timedelta(microseconds=1)) == 0
        assert worker_pass(state, "no_show", deadline) == (0 if checked_in else 1)
        after = snapshot(state)
        assert worker_pass(state, "no_show", deadline + timedelta(seconds=30)) == 0
        assert snapshot(state) == after
        repeated = client.post(url, headers=headers(state), json={"qrPayload": f"room:{room_id}"})
        if checked_in:
            assert repeated.status_code == 200 and repeated.json() == scanned.json()
        else:
            assert repeated.status_code == 409
        assert snapshot(state) == after
    with Session(state.reservation) as db:
        row = db.get(Reservation, reservation_id)
        assert row.status == ("ACTIVE" if checked_in else "NO_SHOW")
        assert row.no_show_at == row.released_at == row.allocation.released_at == (
            None if checked_in else deadline
        )
        assert row.completed_at is None and row.cancelled_at is None
        assert row.start_time == start and row.end_time == end
        operations = list(db.scalars(select(QueueProcessingOperation).where(
            QueueProcessingOperation.source_reservation_id == reservation_id,
        )))
        assert len(operations) == (0 if checked_in else 1)
