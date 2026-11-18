"""Real Backend/Waitlist HTTP and a restartable Reservation processor."""

import os
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt, ResourceAllocation
from app.modules.reservations.service import BookingResource, cancel_reservation, create_reservation
from app.modules.reservations.schemas import ReservationCreateBody
from app.internal_clients import fetch_internal_resource

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "reservation-service"


def stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_ready(process, origin):
    # Native Windows process startup can exceed 15 seconds under parallel suites.
    deadline = time.monotonic() + 30
    with httpx.Client(trust_env=False, timeout=0.5) as client:
        while time.monotonic() < deadline:
            assert process.poll() is None, "Live API exited before readiness"
            try:
                if client.get(origin + "/health/ready").status_code == 200:
                    return
            except httpx.RequestError:
                pass
            time.sleep(0.05)
    pytest.fail("Live API readiness timed out")


@pytest.fixture
def live_flow(tmp_path):
    base_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not base_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL for live offer integration")
    assert (ROOT / "waitlist/app/main.py").is_file(), "Include Waitlist in the test image"
    url = make_url(base_url)
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    names = ["offer_shared_" + uuid4().hex, "offer_reservation_" + uuid4().hex]
    created, engines, processes, logs = [], [], [], []
    env = {
        **os.environ, "PYTHONPATH": "", "PYTHONDONTWRITEBYTECODE": "1", "APP_ENV": "test",
        "BACKEND_INTERNAL_TOKEN": "backend-live-" + uuid4().hex,
        "WAITLIST_INTERNAL_TOKEN": "waitlist-live-" + uuid4().hex,
        "RESERVATION_INTERNAL_TOKEN": "reservation-live-" + uuid4().hex,
        "JWT_SECRET": "live-jwt-" + uuid4().hex,
    }
    # The child APIs communicate only over loopback; don't inherit a host proxy.
    for key in list(env):
        if key.lower() in ("http_proxy", "https_proxy", "all_proxy"):
            env.pop(key)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    try:
        with admin.connect() as connection:
            for name in names:
                connection.execute(text(f'CREATE DATABASE "{name}"'))
                created.append(name)
        shared_url, reservation_url = [url.set(database=name).render_as_string(hide_password=False) for name in names]
        shared, reservation = [create_engine(value) for value in (shared_url, reservation_url)]
        engines.extend((shared, reservation))
        backend_origin = f"http://127.0.0.1:{free_port()}"
        waitlist_origin = f"http://127.0.0.1:{free_port()}"
        while waitlist_origin == backend_origin:
            waitlist_origin = f"http://127.0.0.1:{free_port()}"
        reservation_origin = f"http://127.0.0.1:{free_port()}"
        while reservation_origin in (backend_origin, waitlist_origin):
            reservation_origin = f"http://127.0.0.1:{free_port()}"
        backend_env = {**env, "DATABASE_URL": shared_url, "CATALOG_AVAILABILITY_SOURCE": "backend"}
        waitlist_env = {**env, "WAITLIST_DATABASE_URL": shared_url, "WAITLIST_BACKEND_API_URL": backend_origin,
                        "WAITLIST_APP_ENV": "test", "WAITLIST_RESERVATION_API_URL": reservation_origin}
        reservation_env = {**env, "DATABASE_URL": reservation_url, "BACKEND_API_URL": backend_origin,
                           "WAITLIST_API_URL": waitlist_origin, "RESERVATION_CLAIMS_ENABLED": "true"}
        for cwd, configuration, child_env in (
            (ROOT, ROOT / "alembic.ini", backend_env),
            (ROOT / "waitlist", ROOT / "waitlist/alembic.ini", waitlist_env),
            (SERVICE, SERVICE / "alembic.ini", reservation_env),
        ):
            result = subprocess.run([sys.executable, "-m", "alembic", "-c", str(configuration), "upgrade", "head"],
                                    cwd=cwd, env=child_env, capture_output=True, text=True, timeout=60)
            assert result.returncode == 0, result.stdout + result.stderr

        def launch(cwd, child_env, origin):
            log = (tmp_path / f"process-{len(logs)}.log").open("w+")
            logs.append(log)
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port",
                 origin.rsplit(":", 1)[1], "--no-access-log"], cwd=cwd, env=child_env,
                stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            processes.append(process)
            try:
                wait_ready(process, origin)
            except BaseException:
                log.flush()
                log.seek(0)
                print(log.read()[-4000:])
                raise
            return process

        launch(ROOT / "backend", backend_env, backend_origin)
        waitlist_process = launch(ROOT / "waitlist", waitlist_env, waitlist_origin)
        students = []
        with httpx.Client(trust_env=False, timeout=5) as client:
            for _ in range(3):
                account = {"email": f"live-{uuid4().hex}@example.com", "name": "Offer fixture",
                           "password": "Fixture-passphrase-123!"}
                response = client.post(backend_origin + "/api/v1/auth/register", json=account)
                assert response.status_code == 201, response.text
                user_id = int(response.json()["id"])
                login = client.post(backend_origin + "/api/v1/auth/login",
                                    json={k: account[k] for k in ("email", "password")})
                assert login.status_code == 200, login.text
                students.append((user_id, login.json()["accessToken"]))
        start = datetime.now(UTC) + timedelta(days=1)
        end = start + timedelta(hours=1)
        with shared.begin() as connection:
            resource_id = connection.scalar(text(
                "INSERT INTO resources (category, kind, name, location, capacity) "
                "VALUES ('study', 'ROOM', 'Live offer room', 'Test lab', 4) RETURNING id"
            ))
            entries = []
            for index, (user_id, _) in enumerate(students[1:]):
                entries.append(connection.scalar(text(
                    "INSERT INTO waitlist_entries (user_id, resource_id, desired_start, desired_end, created_at) "
                    "VALUES (:user, :resource, :start, :end, :created) RETURNING id"
                ), {"user": user_id, "resource": resource_id, "start": start, "end": end,
                    "created": datetime.now(UTC) + timedelta(seconds=index)}))
        settings = Settings(_env_file=None, **{k.lower(): v for k, v in reservation_env.items()
                            if k in ("DATABASE_URL", "BACKEND_API_URL", "WAITLIST_API_URL",
                                     "BACKEND_INTERNAL_TOKEN", "WAITLIST_INTERNAL_TOKEN")})
        with Session(reservation) as db, httpx.Client(trust_env=False) as client:
            def lookup(rid):
                resource = fetch_internal_resource(rid, client, settings)
                assert resource is not None
                return BookingResource(id=int(resource.id), status=resource.status, kind=resource.kind)
            booking = create_reservation(db, students[0][0], ReservationCreateBody(
                resourceId=resource_id, startTime=start, endTime=end,
            ), get_resource=lookup, settings=settings)
            cancel_reservation(db, students[0][0], int(booking["id"]))
            operation_id = db.scalar(select(QueueProcessingOperation.id))
        state = SimpleNamespace(shared=shared, reservation=reservation, entries=entries, students=students,
                                operation_id=operation_id, waitlist_origin=waitlist_origin,
                                waitlist_process=waitlist_process, marker=None)

        def run(gate="", *, asynchronous=False):
            marker = tmp_path / (uuid4().hex + ".gate")
            child_env = {**reservation_env, "OFFER_TEST_OPERATION": str(operation_id),
                         "OFFER_TEST_GATE": gate, "OFFER_TEST_MARKER": str(marker)}
            log = (tmp_path / f"processor-{len(logs)}.log").open("w+")
            logs.append(log)
            process = subprocess.Popen([sys.executable, str(SERVICE / "tests/live_offer_runner.py")],
                                       cwd=SERVICE, env={**child_env, "PYTHONPATH": str(SERVICE)},
                                       stdout=log, stderr=log,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            processes.append(process)
            if asynchronous:
                deadline = time.monotonic() + 15
                while not marker.exists():
                    assert process.poll() is None, "Processor exited before the test gate"
                    assert time.monotonic() < deadline, "Processor gate timed out"
                    time.sleep(0.02)
                state.marker = marker
                return process
            code = process.wait(timeout=20)
            log.flush()
            log.seek(0)
            return code, log.read()

        state.run = run
        state.reservation_origin = reservation_origin
        state.reservation_env = reservation_env
        state.start_reservation = lambda: launch(SERVICE, reservation_env, reservation_origin)
        state.settings = Settings(_env_file=None, **{k.lower(): v for k, v in reservation_env.items()
            if k in ("DATABASE_URL", "BACKEND_API_URL", "WAITLIST_API_URL", "BACKEND_INTERNAL_TOKEN",
                     "WAITLIST_INTERNAL_TOKEN", "RESERVATION_INTERNAL_TOKEN")})
        state.restart_waitlist = lambda: launch(ROOT / "waitlist", waitlist_env, waitlist_origin)
        yield state
    finally:
        for process in reversed(processes):
            stop(process)
        for log in logs:
            log.close()
        for engine in engines:
            engine.dispose()
        with admin.connect() as connection:
            for name in reversed(created):
                connection.execute(text(f'DROP DATABASE "{name}"'))
        admin.dispose()


def local(state):
    with Session(state.reservation) as db:
        operation = db.get(QueueProcessingOperation, state.operation_id)
        attempts = list(db.scalars(select(QueueSelectionAttempt).order_by(QueueSelectionAttempt.attempt_number)))
        offers = list(db.scalars(select(Offer).order_by(Offer.id)))
        holds = list(db.scalars(select(ResourceAllocation).where(ResourceAllocation.released_at.is_(None))))
        db.expunge_all()
        return operation, attempts, offers, holds


def remote(state):
    with state.shared.connect() as connection:
        entries = connection.execute(text("SELECT id, status FROM waitlist_entries ORDER BY id")).all()
        operations = connection.execute(text("SELECT * FROM waitlist_operations ORDER BY created_at")).mappings().all()
        return entries, operations


def ready(state):
    operation, attempts, offers, holds = local(state)
    assert operation.status == "COMPLETED"
    assert len(holds) == 1
    pending = [offer for offer in offers if offer.status == "PENDING"]
    assert len(pending) == 1 and holds[0].offer_id == pending[0].id
    assert holds[0].queue_operation_id is None and holds[0].reservation_id is None
    assert pending[0].ready_at is not None and pending[0].expires_at > pending[0].ready_at
    return attempts, offers, pending[0]


def test_live_release_to_offer(live_flow):
    state = live_flow
    operation, _, offers, holds = local(state)
    assert operation.status == "PROCESSING" and not offers
    assert len(holds) == 1 and holds[0].queue_operation_id == operation.id
    code, output = state.run()
    assert code == 0, output
    attempts, offers, offer = ready(state)
    assert len(attempts) == len(offers) == 1
    assert offer.waitlist_entry_id == state.entries[0]
    entries, operations = remote(state)
    assert [entry.status for entry in entries] == ["OFFERED", "WAITING"]
    assert len(operations) == 2
    assert state.run()[0] == 0
    assert ready(state)[2].ready_at == offer.ready_at
    assert ready(state)[2].expires_at == offer.expires_at


def test_live_acknowledgment_recovers_after_processor_termination(live_flow):
    state = live_flow
    process = state.run("after_ack", asynchronous=True)
    _, attempts, offers, holds = local(state)
    assert offers[0].status == "AWAITING_ACK" and offers[0].ready_at is None
    assert holds[0].offer_id == offers[0].id
    entries, operations = remote(state)
    assert entries[0].status == "OFFERED"
    acknowledgments = [op for op in operations if op["operation_type"] == "ACKNOWLEDGE"]
    assert len(acknowledgments) == 1 and acknowledgments[0]["offer_id"] == offers[0].id
    assert acknowledgments[0]["operation_id"] == attempts[0].operation_id
    stop(process)
    assert state.run()[0] == 0
    resumed_attempts, resumed_offers, pending = ready(state)
    assert len(resumed_attempts) == len(resumed_offers) == 1
    assert pending.id == offers[0].id and resumed_attempts[0].operation_id == attempts[0].operation_id
    assert len(remote(state)[1]) == 2


def test_live_leave_between_selection_and_acknowledgment(live_flow):
    state = live_flow
    process = state.run("before_ack", asynchronous=True)
    with httpx.Client(trust_env=False, timeout=5) as client:
        response = client.delete(f"{state.waitlist_origin}/api/v1/waitlists/{state.entries[0]}",
                                 headers={"Authorization": "Bearer " + state.students[1][1]})
        assert response.status_code == 200, response.text
    state.marker.with_suffix(".release").touch()
    assert process.wait(timeout=20) == 0
    attempts, offers, pending = ready(state)
    assert len(offers) == 2 and offers[0].status == "INVALIDATED"
    assert offers[0].close_reason == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert attempts[0].status == "CONFLICT"
    assert pending.waitlist_entry_id == state.entries[1]
    assert [entry.status for entry in remote(state)[0]] == ["CANCELLED", "OFFERED"]


def test_live_waitlist_outage_preserves_request_then_recovers(live_flow):
    state = live_flow
    stop(state.waitlist_process)
    code, output = state.run()
    assert code != 0 and "INTERNAL_DEPENDENCY_UNAVAILABLE" in output
    operation, attempts, offers, holds = local(state)
    assert operation.status == "PROCESSING" and not offers
    assert len(attempts) == 1 and attempts[0].status == "PREPARED"
    assert holds[0].queue_operation_id == operation.id and not remote(state)[1]
    state.restart_waitlist()
    assert state.run()[0] == 0
    resumed_attempts, _, _ = ready(state)
    assert resumed_attempts[0].operation_id == attempts[0].operation_id
