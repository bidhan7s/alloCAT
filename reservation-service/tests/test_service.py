"""Booking logic checks against PostgreSQL."""

import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier, Event, local
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2030, 1, 5, 14, tzinfo=UTC)
START = NOW + timedelta(days=1)
END = START + timedelta(hours=1)


class BookingServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
        if not database_url:
            raise unittest.SkipTest(
                "Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL checks"
            )

        cls.admin = create_engine(database_url)
        cls.addClassCleanup(cls.admin.dispose)

        # A unique schema keeps these tests separate from other tests.
        cls.schema = f"test_booking_{uuid4().hex}"

        with cls.admin.begin() as connection:
            connection.execute(
                text(f'CREATE SCHEMA "{cls.schema}"')
            )

        cls.addClassCleanup(cls._drop_schema)

        url = make_url(database_url).update_query_dict({
            "options": (
                f"-csearch_path={cls.schema},public "
                "-cstatement_timeout=10000"
            ),
        })
        cls.database_url = url.render_as_string(
            hide_password=False
        )
        cls.engine = create_engine(url)
        cls.addClassCleanup(cls.engine.dispose)

        # Build the real schema using the application's migrations.
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "-c",
                str(ROOT / "alembic.ini"),
                "upgrade",
                "head",
            ],
            cwd=ROOT,
            env={
                **os.environ,
                "DATABASE_URL": cls.database_url,
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode:
            raise AssertionError(result.stderr)

    @classmethod
    def _drop_schema(cls):
        with cls.admin.begin() as connection:
            connection.execute(
                text(f'DROP SCHEMA "{cls.schema}" CASCADE')
            )

    def setUp(self):
        # Empty only this test suite's temporary tables.
        with self.engine.begin() as connection:
            connection.execute(text(
                "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, check_ins, resource_allocations, reservations "
                "RESTART IDENTITY"
            ))

        with patch.dict(os.environ, {
            "DATABASE_URL": self.database_url,
        }):
            from app.core.config import Settings
            from app.modules.reservations import availability, service

        self.availability = availability
        self.service = service
        self.settings = Settings(
            _env_file=None,
            database_url=self.database_url,
            reservation_max_duration_minutes=120,
            reservation_advance_days=7,
        )
        self.lookup = Mock(return_value=service.BookingResource(
            id=1,
            status="ACTIVE",
            kind="ROOM",
        ))

        # Fixed time prevents tests from depending on today's date.
        clock = self.enterContext(
            patch.object(service, "datetime")
        )
        clock.now.return_value = NOW
        from app.modules.reservations import account_limit

        limit_clock = self.enterContext(patch.object(account_limit, "datetime"))
        limit_clock.now.return_value = NOW

    def _book(self, *, start=START, end=END, resource_id=1, user_id=7):
        from app.modules.reservations.schemas import (
            ReservationCreateBody,
        )

        body = ReservationCreateBody(
            resourceId=resource_id,
            startTime=start,
            endTime=end,
        )

        with Session(self.engine) as session:
            return self.service.create_reservation(
                session,
                user_id=user_id,
                data=body,
                get_resource=self.lookup,
                settings=self.settings,
            )

    def _cancel(self, reservation_id, *, user_id=7):
        with Session(self.engine) as session:
            return self.service.cancel_reservation(session, user_id, int(reservation_id))

    def _unavailable(self, resource_ids, *, start=START, end=END):
        with Session(self.engine) as session:
            return self.availability.unavailable_resource_ids(
                session, resource_ids, start_time=start, end_time=end,
            )

    def test_batch_availability_only_returns_requested_blocked_resources(self):
        self._book()
        self.lookup.return_value = self.service.BookingResource(
            id=3, status="ACTIVE", kind="EQUIPMENT",
        )
        self._book(resource_id=3)

        self.assertEqual(self._unavailable([1, 2, 1]), frozenset({1}))
        self.assertEqual(self._unavailable([2, 999]), frozenset())
        self.assertEqual(self._counts(), (2, 2))

    def test_batch_availability_detects_overlaps_but_allows_adjacent_slots(self):
        self._book()
        cases = [
            (START, END, True),
            (START - timedelta(minutes=15), START + timedelta(minutes=15), True),
            (END - timedelta(minutes=15), END + timedelta(minutes=15), True),
            (START - timedelta(minutes=15), END + timedelta(minutes=15), True),
            (START + timedelta(minutes=15), END - timedelta(minutes=15), True),
            (START - timedelta(hours=1), START, False),
            (END, END + timedelta(hours=1), False),
            (START - timedelta(hours=2), START - timedelta(hours=1), False),
            (END + timedelta(hours=1), END + timedelta(hours=2), False),
        ]
        for start, end, blocked in cases:
            with self.subTest(start=start, end=end):
                self.assertEqual(
                    self._unavailable([1], start=start, end=end),
                    frozenset({1}) if blocked else frozenset(),
                )

        offset = timezone(timedelta(hours=-5))
        self.assertEqual(
            self._unavailable(
                [1], start=START.astimezone(offset), end=END.astimezone(offset),
            ),
            frozenset({1}),
        )

    def test_batch_availability_stays_blocked_during_queue_processing(self):
        reservation = self._book()
        self.assertEqual(self._unavailable([1]), frozenset({1}))

        self._cancel(reservation["id"])
        self.assertEqual(self._unavailable([1]), frozenset({1}))
        with self.assertRaises(HTTPException) as caught:
            self._book()
        self.assertEqual(caught.exception.status_code, 409)

    def test_batch_availability_does_not_release_a_past_deadline_allocation(self):
        self._book()
        with patch.object(self.availability, "datetime") as clock:
            clock.now.return_value = START + timedelta(minutes=16)

            self.assertEqual(
                self._unavailable([1], start=START + timedelta(minutes=30)),
                frozenset({1}),
            )

    def test_batch_availability_includes_offers_and_deduplicates_resource_ids(self):
        from app.models import (
            Offer, QueueProcessingOperation, QueueSelectionAttempt, Reservation, ResourceAllocation,
        )

        with Session(self.engine) as session:
            for resource_id, start, end, released in (
                (1, START, START + timedelta(minutes=30), False),
                (1, START + timedelta(minutes=30), END, False),
                (2, START, END, True),
            ):
                source = Reservation(user_id=7, resource_id=resource_id, start_time=start,
                                     end_time=end, status="CANCELLED", cancelled_at=NOW, released_at=NOW)
                session.add(source)
                session.flush()
                operation = QueueProcessingOperation(
                    source_reservation_id=source.id, release_reason="CANCELLATION",
                    resource_id=resource_id, queue_start=start, queue_end=end,
                    protected_start=start, protected_end=end, status="COMPLETED", finished_at=NOW,
                )
                session.add(operation)
                session.flush()
                attempt = QueueSelectionAttempt(
                    operation_id=uuid4(), queue_processing_id=operation.id, attempt_number=1,
                    status="ACKNOWLEDGED", selected_entry_id=source.id, selected_user_id=7,
                    finished_at=NOW,
                )
                session.add(attempt)
                session.flush()
                offer = Offer(
                    selection_operation_id=attempt.operation_id, waitlist_entry_id=source.id,
                    user_id=7, resource_id=resource_id, queue_start=start, queue_end=end,
                    start_time=start, end_time=end, created_at=NOW, acknowledged_at=NOW,
                    ready_at=NOW, expires_at=NOW + timedelta(minutes=5),
                    status="INVALIDATED" if released else "PENDING",
                    closed_at=NOW if released else None,
                    close_reason="RESOURCE_INELIGIBLE" if released else None,
                )
                session.add(offer)
                session.flush()
                session.add(ResourceAllocation(
                    resource_id=resource_id, offer_id=offer.id, start_time=start, end_time=end,
                    released_at=NOW if released else None,
                ))
            session.commit()

        self.assertEqual(self._unavailable([1, 2]), frozenset({1}))

    def test_batch_availability_checks_500_resources_with_one_database_query(self):
        from app.models import Reservation, ResourceAllocation

        with Session(self.engine) as session:
            session.add_all([
                Reservation(
                    user_id=7, resource_id=resource_id, start_time=START, end_time=END,
                    allocation=ResourceAllocation(resource_id=resource_id, start_time=START, end_time=END),
                )
                for resource_id in range(1, 501, 2)
            ])
            session.commit()

        statements = []

        def record_statement(connection, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_statement)
        try:
            blocked = self._unavailable(list(range(1, 501)))
        finally:
            event.remove(self.engine, "before_cursor_execute", record_statement)

        self.assertEqual(blocked, frozenset(range(1, 501, 2)))
        self.assertEqual(len(statements), 1)

    def test_batch_availability_skips_database_for_empty_candidates(self):
        session = Mock(spec=Session)

        self.assertEqual(
            self.availability.unavailable_resource_ids(
                session, [], start_time=START, end_time=END,
            ),
            frozenset(),
        )
        session.scalars.assert_not_called()

    def test_batch_availability_propagates_database_failure(self):
        session = Mock(spec=Session)
        failure = OperationalError("SELECT", {}, RuntimeError("Database unavailable"))
        session.scalars.side_effect = failure

        with self.assertRaises(OperationalError) as error:
            self.availability.unavailable_resource_ids(
                session, [1, 2], start_time=START, end_time=END,
            )

        self.assertIs(error.exception, failure)

    def test_availability_endpoint_reads_committed_booking_and_cancellation(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        reservation = self._book()
        requests = []

        def handler(request):
            requests.append(request)
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            return httpx.Response(200, json={"id": "7", "role": "student"})

        def backend_client():
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                yield client

        def database():
            with Session(self.engine) as session:
                yield session

        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: backend_client,
        }
        with TestClient(app) as client:
            for cancelled in (False, True):
                if cancelled:
                    self._cancel(reservation["id"])
                response = client.post(
                    "/api/v1/reservations/availability",
                    headers={"Authorization": "Bearer existing-token"},
                    json={
                        "resourceIds": [1, 2],
                        "startTime": START.isoformat(), "endTime": END.isoformat(),
                    },
                )

                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["items"], [
                    {"resourceId": "1", "isAvailable": False},
                    {"resourceId": "2", "isAvailable": True},
                ])
        self.assertEqual(len(requests), 2)
        self.assertEqual(self._counts(), (1, 2))
        with self.engine.connect() as connection:
            allocation_owners = connection.execute(text(
                "SELECT reservation_id, queue_operation_id, released_at "
                "FROM resource_allocations ORDER BY id"
            )).all()
            operation_id = connection.scalar(text(
                "SELECT id FROM queue_processing_operations "
                "WHERE source_reservation_id = :id AND status = 'PROCESSING'"
            ), {"id": int(reservation["id"])})
        self.assertIsNotNone(operation_id)
        self.assertEqual(allocation_owners, [
            (int(reservation["id"]), None, NOW),
            (None, operation_id, None),
        ])

    def _cancellation_snapshot(self, reservation_id):
        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT * FROM reservations WHERE id = :id"
            ), {"id": int(reservation_id)}).mappings().one()
            allocation = connection.execute(text(
                "SELECT * FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": int(reservation_id)}).mappings().one()
            return dict(reservation), dict(allocation)

    def test_cancellation_preserves_history_and_releases_room_or_equipment(self):
        for resource_id, kind in ((1, "ROOM"), (2, "EQUIPMENT")):
            with self.subTest(kind=kind):
                self.lookup.return_value = self.service.BookingResource(
                    id=resource_id, status="ACTIVE", kind=kind,
                )
                booking = self._book(resource_id=resource_id)
                before_reservation, before_allocation = self._cancellation_snapshot(booking["id"])

                result = self._cancel(booking["id"])

                reservation, allocation = self._cancellation_snapshot(booking["id"])
                self.assertEqual(result, {
                    "id": booking["id"], "status": "CANCELLED",
                    "cancelledAt": NOW.isoformat(), "releasedAt": NOW.isoformat(),
                })
                self.assertEqual(reservation["status"], "CANCELLED")
                self.assertEqual(reservation["cancelled_at"], NOW)
                self.assertEqual(reservation["released_at"], NOW)
                self.assertEqual(allocation["released_at"], NOW)
                for field in ("id", "user_id", "resource_id", "start_time", "end_time",
                              "created_at", "checkin_deadline"):
                    self.assertEqual(reservation[field], before_reservation[field])
                for field in ("id", "reservation_id", "resource_id", "start_time",
                              "end_time", "created_at"):
                    self.assertEqual(allocation[field], before_allocation[field])
                with Session(self.engine) as session:
                    history = self.service.list_personal_reservations(session, 7)
                    saved = next(row for row in history if str(row.id) == booking["id"])
                    self.assertEqual(saved.status, "CANCELLED")

    def test_cancellation_hides_other_owners_and_missing_reservations(self):
        booking = self._book()
        before = self._cancellation_snapshot(booking["id"])
        for reservation_id, user_id in ((booking["id"], 8), (999999, 7)):
            with self.subTest(reservation_id=reservation_id, user_id=user_id):
                with self.assertRaises(HTTPException) as caught:
                    self._cancel(reservation_id, user_id=user_id)
                self.assertEqual(caught.exception.status_code, 404)
                self.assertEqual(caught.exception.detail["code"], "RESERVATION_NOT_FOUND")
                self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_cancellation_rejects_exact_start_and_later_without_changes(self):
        booking = self._book()
        before = self._cancellation_snapshot(booking["id"])
        for moment in (START, START + timedelta(microseconds=1), END):
            with self.subTest(moment=moment):
                self.service.datetime.now.return_value = moment
                with self.assertRaises(HTTPException) as caught:
                    self._cancel(booking["id"])
                self.assertEqual(caught.exception.status_code, 409)
                self.assertEqual(caught.exception.detail["code"], "RESERVATION_ALREADY_STARTED")
                self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_cancellation_accepts_one_microsecond_before_start(self):
        booking = self._book()
        moment = START - timedelta(microseconds=1)
        self.service.datetime.now.return_value = moment
        self._cancel(booking["id"])
        reservation, allocation = self._cancellation_snapshot(booking["id"])
        self.assertEqual(reservation["cancelled_at"], moment)
        self.assertEqual(allocation["released_at"], moment)

    def test_cancellation_rejects_every_other_status_without_changes(self):
        statuses = ("AWAITING_CHECKIN", "ACTIVE", "COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED")
        for index, status in enumerate(statuses):
            with self.subTest(status=status):
                start = START + timedelta(hours=index)
                booking = self._book(start=start, end=start + timedelta(hours=1))
                with self.engine.begin() as connection:
                    connection.execute(text(
                        "UPDATE reservations SET status = :status, "
                        "cancelled_at = :cancelled_at, "
                        "no_show_at = :no_show_at, "
                        "completed_at = :completed_at, "
                        "released_at = CASE WHEN :held THEN NULL ELSE :now END WHERE id = :id"
                    ), {"id": int(booking["id"]), "status": status, "now": NOW,
                        "cancelled_at": NOW if status == "CANCELLED" else None,
                        "no_show_at": NOW if status == "NO_SHOW" else None,
                        "completed_at": NOW if status == "COMPLETED" else None,
                        "held": status in ("AWAITING_CHECKIN", "ACTIVE")})
                    if status not in ("AWAITING_CHECKIN", "ACTIVE"):
                        connection.execute(text(
                            "UPDATE resource_allocations SET released_at = :now "
                            "WHERE reservation_id = :id"
                        ), {"now": NOW, "id": int(booking["id"])})
                before = self._cancellation_snapshot(booking["id"])
                with self.assertRaises(HTTPException) as caught:
                    self._cancel(booking["id"])
                self.assertEqual(caught.exception.status_code, 409)
                self.assertEqual(caught.exception.detail["code"], "RESERVATION_NOT_CANCELLABLE")
                self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_repeated_cancellation_preserves_original_timestamps(self):
        booking = self._book()
        self._cancel(booking["id"])
        before = self._cancellation_snapshot(booking["id"])
        self.service.datetime.now.return_value = NOW + timedelta(minutes=1)
        with self.assertRaises(HTTPException) as caught:
            self._cancel(booking["id"])
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_cancellation_failure_after_flush_rolls_back_both_records(self):
        booking = self._book()
        before = self._cancellation_snapshot(booking["id"])
        with Session(self.engine) as session:
            def fail_commit():
                session.flush()
                pending = session.execute(text(
                    "SELECT r.status, r.cancelled_at, r.released_at, "
                    "a.released_at AS allocation_released_at "
                    "FROM reservations r JOIN resource_allocations a "
                    "ON a.reservation_id = r.id WHERE r.id = :id"
                ), {"id": int(booking["id"])}).mappings().one()
                self.assertEqual(dict(pending), {
                    "status": "CANCELLED", "cancelled_at": NOW,
                    "released_at": NOW, "allocation_released_at": NOW,
                })
                raise RuntimeError("Simulated failure before commit")

            with patch.object(session, "commit", side_effect=fail_commit):
                with self.assertRaisesRegex(RuntimeError, "Simulated failure"):
                    self.service.cancel_reservation(session, 7, int(booking["id"]))
            self.assertFalse(session.in_transaction())
        self.assertEqual(self._cancellation_snapshot(booking["id"]), before)
        retry_time = NOW + timedelta(minutes=1)
        self.service.datetime.now.return_value = retry_time
        self.assertEqual(self._cancel(booking["id"])["status"], "CANCELLED")
        reservation, allocation = self._cancellation_snapshot(booking["id"])
        self.assertEqual(reservation["status"], "CANCELLED")
        self.assertEqual(reservation["cancelled_at"], retry_time)
        self.assertEqual(reservation["released_at"], retry_time)
        self.assertEqual(allocation["released_at"], retry_time)

    def test_cancellation_protects_slot_from_another_student(self):
        booking = self._book()
        with self.assertRaises(HTTPException) as caught:
            self._book(user_id=8)
        self.assertEqual(caught.exception.status_code, 409)
        self._cancel(booking["id"])
        with self.assertRaises(HTTPException) as held:
            self._book(user_id=8)
        self.assertEqual(held.exception.status_code, 409)
        reservation, allocation = self._cancellation_snapshot(booking["id"])
        self.assertEqual(reservation["status"], "CANCELLED")
        self.assertEqual(allocation["released_at"], NOW)

    def test_inconsistent_allocation_is_rejected_and_rolled_back(self):
        booking = self._book()
        before = self._cancellation_snapshot(booking["id"])
        statements = (
            "DELETE FROM resource_allocations WHERE reservation_id = :id",
            "UPDATE resource_allocations SET released_at = :now WHERE reservation_id = :id",
        )
        for statement in statements:
            with self.subTest(statement=statement):
                # Deferred constraints allow an inconsistent intermediate state,
                # but it must never be committed as a successful cancellation.
                with Session(self.engine) as session:
                    session.execute(text(statement), {"id": int(booking["id"]), "now": NOW})
                    with self.assertRaises(HTTPException) as caught:
                        self.service.cancel_reservation(session, 7, int(booking["id"]))
                    self.assertEqual(caught.exception.status_code, 500)
                    self.assertEqual(caught.exception.detail["code"], "INTERNAL_ERROR")
                    self.assertFalse(session.in_transaction())
                self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_simultaneous_cancellations_have_one_winner(self):
        booking = self._book()
        barrier = Barrier(2)

        def attempt():
            barrier.wait(timeout=10)
            try:
                return self._cancel(booking["id"])["status"]
            except HTTPException as error:
                self.assertEqual(error.status_code, 409)
                return error.detail["code"]

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(attempt) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(sorted(results), ["CANCELLED", "RESERVATION_NOT_CANCELLABLE"])
        reservation, allocation = self._cancellation_snapshot(booking["id"])
        self.assertEqual(reservation["cancelled_at"], NOW)
        self.assertEqual(reservation["released_at"], NOW)
        self.assertEqual(allocation["released_at"], NOW)

    def test_cancellation_refreshes_a_previously_loaded_reservation(self):
        from app.models import Reservation

        booking = self._book()
        with Session(self.engine) as session:
            cached = session.get(Reservation, int(booking["id"]))
            self.assertEqual(cached.status, "CONFIRMED")
            self._cancel(booking["id"])
            before = self._cancellation_snapshot(booking["id"])
            with self.assertRaises(HTTPException) as caught:
                self.service.cancel_reservation(session, 7, int(booking["id"]))
            self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_cancellation_route_authenticates_and_persists_atomic_release(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        booking = self._book(user_id=17)
        before_reservation, before_allocation = self._cancellation_snapshot(booking["id"])
        requests = []

        def handler(request):
            requests.append(request)
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            return httpx.Response(200, json={"id": "17", "role": "student"})

        def database():
            with Session(self.engine) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        # Keep the real account check, cancellation context, route, and service.
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        client = self.enterContext(TestClient(app))

        response = client.post(
            f"/api/v1/reservations/{booking['id']}/cancel",
            headers={"Authorization": "Bearer existing-token"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {
            "id": booking["id"], "status": "CANCELLED",
            "cancelledAt": "2030-01-05T14:00:00Z",
            "releasedAt": "2030-01-05T14:00:00Z",
        })
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(len(requests), 1)
        reservation, allocation = self._cancellation_snapshot(booking["id"])
        self.assertEqual(reservation["status"], "CANCELLED")
        self.assertEqual(reservation["cancelled_at"], NOW)
        self.assertEqual(reservation["released_at"], NOW)
        self.assertEqual(allocation["released_at"], NOW)
        self.assertEqual(reservation["id"], before_reservation["id"])
        self.assertEqual(reservation["user_id"], 17)
        self.assertEqual(reservation["start_time"], before_reservation["start_time"])
        self.assertEqual(reservation["end_time"], before_reservation["end_time"])
        self.assertEqual(allocation["id"], before_allocation["id"])
        self.assertEqual(allocation["reservation_id"], reservation["id"])

    def test_cancellation_route_rejects_another_owner_without_changes(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        def handler(request):
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            return httpx.Response(200, json={"id": "17", "role": "student"})

        def database():
            with Session(self.engine) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        client = self.enterContext(TestClient(app))

        booking = self._book(user_id=8)
        before = self._cancellation_snapshot(booking["id"])

        response = client.post(
            f"/api/v1/reservations/{booking['id']}/cancel",
            headers={"Authorization": "Bearer existing-token"},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()["detail"]["code"], "RESERVATION_NOT_FOUND")
        self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_cancellation_route_rejects_exact_start_and_later_without_changes(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        def handler(request):
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            return httpx.Response(200, json={"id": "17", "role": "student"})

        def database():
            with Session(self.engine) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        client = self.enterContext(TestClient(app))

        booking = self._book(user_id=17)
        before = self._cancellation_snapshot(booking["id"])

        for moment in (START, START + timedelta(microseconds=1), END):
            with self.subTest(moment=moment):
                self.service.datetime.now.return_value = moment
                response = client.post(
                    f"/api/v1/reservations/{booking['id']}/cancel",
                    headers={"Authorization": "Bearer existing-token"},
                )

                self.assertEqual(response.status_code, 409, response.text)
                self.assertEqual(
                    response.json()["detail"]["code"], "RESERVATION_ALREADY_STARTED",
                )
                self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_cancellation_route_rejects_other_statuses_without_changes(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        def handler(request):
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            return httpx.Response(200, json={"id": "17", "role": "student"})

        def database():
            with Session(self.engine) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        client = self.enterContext(TestClient(app))

        statuses = ("AWAITING_CHECKIN", "ACTIVE", "COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED")
        for index, status in enumerate(statuses):
            with self.subTest(status=status):
                start = START + timedelta(hours=index)
                booking = self._book(
                    user_id=17, start=start, end=start + timedelta(hours=1),
                )
                with self.engine.begin() as connection:
                    connection.execute(text(
                        "UPDATE reservations SET status = :status, "
                        "cancelled_at = :cancelled_at, "
                        "no_show_at = :no_show_at, "
                        "completed_at = :completed_at, "
                        "released_at = CASE WHEN :held THEN NULL ELSE :now END WHERE id = :id"
                    ), {"id": int(booking["id"]), "status": status, "now": NOW,
                        "cancelled_at": NOW if status == "CANCELLED" else None,
                        "no_show_at": NOW if status == "NO_SHOW" else None,
                        "completed_at": NOW if status == "COMPLETED" else None,
                        "held": status in ("AWAITING_CHECKIN", "ACTIVE")})
                    if status not in ("AWAITING_CHECKIN", "ACTIVE"):
                        connection.execute(text(
                            "UPDATE resource_allocations SET released_at = :now "
                            "WHERE reservation_id = :id"
                        ), {"now": NOW, "id": int(booking["id"])})
                before = self._cancellation_snapshot(booking["id"])

                response = client.post(
                    f"/api/v1/reservations/{booking['id']}/cancel",
                    headers={"Authorization": "Bearer existing-token"},
                )

                self.assertEqual(response.status_code, 409, response.text)
                self.assertEqual(
                    response.json()["detail"]["code"], "RESERVATION_NOT_CANCELLABLE",
                )
                self.assertEqual(self._cancellation_snapshot(booking["id"]), before)

    def test_booking_route_uses_backend_apis_and_persists_resource_deadlines(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        requests = []
        role = "student"
        kind = "ROOM"

        def handler(request):
            requests.append(request)
            if request.url.path == "/api/v1/users/me":
                # Each role books twice; the cap is account-wide across kinds.
                account_id = "17" if role == "student" else "18"
                return httpx.Response(200, json={"id": account_id, "role": role})
            self.assertEqual(request.url.path, "/api/v1/resources/1")
            return httpx.Response(
                200, json={"id": "1", "status": "ACTIVE", "kind": kind},
            )

        def database():
            with Session(self.engine) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        client = self.enterContext(TestClient(app))

        cases = [
            ("student", "ROOM"), ("administrator", "ROOM"),
            ("student", "EQUIPMENT"), ("administrator", "EQUIPMENT"),
        ]
        for index, (role, kind) in enumerate(cases):
            with self.subTest(role=role, kind=kind):
                account_id = 17 if role == "student" else 18
                requests.clear()
                start = START + timedelta(hours=index)
                end = start + timedelta(hours=1)
                response = client.post(
                    "/api/v1/reservations",
                    headers={"Authorization": "Bearer existing-token"},
                    json={
                        "resourceId": 1,
                        "startTime": start.isoformat(),
                        "endTime": end.isoformat(),
                    },
                )

                self.assertEqual(response.status_code, 201, response.text)
                self.assertEqual(response.json()["userId"], str(account_id))
                self.assertEqual(
                    [request.url.path for request in requests],
                    ["/api/v1/users/me", "/api/v1/resources/1"],
                )
                with Session(self.engine) as session:
                    reservation = session.get(
                        self.service.Reservation, int(response.json()["id"]),
                    )
                    self.assertEqual(reservation.user_id, account_id)
                    self.assertEqual(reservation.allocation.resource_id, 1)
                    self.assertEqual(reservation.allocation.start_time, start)
                    self.assertEqual(reservation.allocation.end_time, end)
                    expected_deadline = (
                        start + timedelta(minutes=15) if kind == "ROOM" else None
                    )
                    self.assertEqual(reservation.checkin_deadline, expected_deadline)

        self.assertEqual(self._counts(), (4, 4))

        for role in ("student", "administrator"):
            response = client.post(
                "/api/v1/reservations", headers={"Authorization": "Bearer existing-token"},
                json={"resourceId": 1, "startTime": (END + timedelta(days=1)).isoformat(),
                      "endTime": (END + timedelta(days=1, hours=1)).isoformat()},
            )
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(response.json()["detail"]["code"], "RESERVATION_LIMIT_REACHED")
        self.assertEqual(self._counts(), (4, 4))

    def test_personal_list_excludes_other_users(self):
        own = self._book()
        self._book(start=END, end=END + timedelta(hours=1), user_id=8)

        with Session(self.engine) as session:
            reservations = self.service.list_personal_reservations(session, 7)
            self.assertEqual([str(row.id) for row in reservations], [own["id"]])

    def test_personal_list_retains_terminal_history_in_deterministic_order(self):
        with patch.object(self.service, "datetime") as clock:
            clock.now.return_value = NOW - timedelta(days=3)
            cancelled = self._book(
                start=NOW - timedelta(days=2),
                end=NOW - timedelta(days=2) + timedelta(hours=1),
            )
        no_show = self._book()
        self.lookup.return_value = self.service.BookingResource(
            id=2, status="ACTIVE", kind="ROOM"
        )
        confirmed = self._book(resource_id=2)

        with self.engine.begin() as connection:
            for booking, status, timestamp in (
                (cancelled, "CANCELLED", "cancelled_at"),
                (no_show, "NO_SHOW", "no_show_at"),
            ):
                connection.execute(text(
                    f"UPDATE reservations SET status = :status, {timestamp} = :now, "
                    "released_at = :now WHERE id = :id"
                ), {"status": status, "now": NOW, "id": int(booking["id"])})
                connection.execute(text(
                    "UPDATE resource_allocations SET released_at = :now "
                    "WHERE reservation_id = :id"
                ), {"now": NOW, "id": int(booking["id"])})

        with Session(self.engine) as session:
            reservations = self.service.list_personal_reservations(session, 7)
            self.assertEqual(
                [str(row.id) for row in reservations],
                [confirmed["id"], no_show["id"], cancelled["id"]],
            )
            self.assertEqual(
                [row.status for row in reservations],
                ["CONFIRMED", "NO_SHOW", "CANCELLED"],
            )

    def test_personal_list_is_empty_for_user_without_reservations(self):
        self._book(user_id=8)

        with Session(self.engine) as session:
            self.assertEqual(self.service.list_personal_reservations(session, 7), [])

    def _counts(self):
        with self.engine.connect() as connection:
            row = connection.execute(text(
                "SELECT "
                "(SELECT count(*) FROM reservations), "
                "(SELECT count(*) FROM resource_allocations)"
            )).one()
            return tuple(row)

    def _resource_summary(self, resource_id=1):
        from app.modules.reservations.schemas import ReservationResourceSummary

        return ReservationResourceSummary(
            id=str(resource_id), name="Study room", kind="ROOM", location="Library"
        )

    def test_personal_response_enriches_history_and_reuses_resource_lookup(self):
        first = self._book()
        second = self._book(start=END, end=END + timedelta(hours=1))
        self._book(start=END + timedelta(hours=1),
                   end=END + timedelta(hours=2), user_id=8)
        lookup = Mock(return_value=self._resource_summary())

        with Session(self.engine) as session:
            result = self.service.get_personal_reservations(
                session, 7, get_resource=lookup
            )

        self.assertEqual([item.id for item in result.items], [second["id"], first["id"]])
        self.assertEqual(result.items[0].resource, self._resource_summary())
        self.assertEqual(result.items[0].resource_id, "1")
        self.assertEqual(result.items[0].start_time, END)
        self.assertEqual(result.items[0].end_time, END + timedelta(hours=1))
        self.assertEqual(result.items[0].start_time.tzinfo, UTC)
        lookup.assert_called_once_with(1)

    def test_missing_resource_keeps_history_and_caches_missing_lookup(self):
        self._book()
        self._book(start=END, end=END + timedelta(hours=1))
        lookup = Mock(return_value=None)

        with Session(self.engine) as session:
            result = self.service.get_personal_reservations(
                session, 7, get_resource=lookup
            )

        self.assertEqual(len(result.items), 2)
        self.assertTrue(all(item.resource is None for item in result.items))
        lookup.assert_called_once_with(1)
        self.assertEqual(self._counts(), (2, 2))

    def test_empty_personal_response_does_not_lookup_resources(self):
        self._book(user_id=8)
        lookup = Mock()

        with Session(self.engine) as session:
            result = self.service.get_personal_reservations(
                session, 7, get_resource=lookup
            )

        self.assertEqual(result.items, [])
        lookup.assert_not_called()

    def test_resource_outage_propagates_without_changing_records(self):
        self._book()
        error = self.service.reservation_error(
            503, "RESOURCE_SERVICE_UNAVAILABLE", "Please try again."
        )
        lookup = Mock(side_effect=error)

        with Session(self.engine) as session:
            with self.assertRaises(HTTPException) as caught:
                self.service.get_personal_reservations(session, 7, get_resource=lookup)

        self.assertIs(caught.exception, error)
        self.assertEqual(self._counts(), (1, 1))

    def test_wrong_resource_summary_is_rejected(self):
        self._book()
        lookup = Mock(return_value=self._resource_summary(999))

        with Session(self.engine) as session:
            with self.assertRaises(HTTPException) as caught:
                self.service.get_personal_reservations(session, 7, get_resource=lookup)

        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["code"], "RESOURCE_SERVICE_UNAVAILABLE")

    def test_get_route_runs_owner_query_with_real_account_and_resource_adapters(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        own = self._book()
        newer = self._book(start=END, end=END + timedelta(hours=1))
        self.lookup.return_value = self.service.BookingResource(
            id=2, status="ACTIVE", kind="ROOM",
        )
        self._book(resource_id=2, user_id=8)
        requests = []
        resource_response = httpx.Response(
            200, json={**self._resource_summary().model_dump(), "status": "RETIRED"},
        )

        def handler(request):
            requests.append(request)
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            if request.url.path == "/api/v1/users/me":
                return httpx.Response(200, json={"id": "7", "role": "student"})
            self.assertEqual(request.url.path, "/api/v1/resources/1")
            return resource_response

        def database_session():
            with Session(self.engine) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: database_session,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/reservations?userId=8",
                headers={"Authorization": "Bearer existing-token"},
            )

            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(response.json(), {"items": [
                {
                    "id": newer["id"], "resourceId": "1",
                    "resource": self._resource_summary().model_dump(),
                    "startTime": "2030-01-06T15:00:00Z",
                    "endTime": "2030-01-06T16:00:00Z", "status": "CONFIRMED",
                    "checkinDeadline": "2030-01-06T15:15:00Z",
                },
                {
                    "id": own["id"], "resourceId": "1",
                    "resource": self._resource_summary().model_dump(),
                    "startTime": "2030-01-06T14:00:00Z",
                    "endTime": "2030-01-06T15:00:00Z", "status": "CONFIRMED",
                    "checkinDeadline": "2030-01-06T14:15:00Z",
                },
            ]})
            self.assertEqual(
                [request.url.path for request in requests],
                ["/api/v1/users/me", "/api/v1/resources/1"],
            )

            resource_response = httpx.Response(
                404, json={"detail": {"code": "RESOURCE_NOT_FOUND"}},
            )
            requests.clear()
            missing = client.get(
                "/api/v1/reservations", headers={"Authorization": "Bearer existing-token"},
            )
            self.assertEqual(missing.status_code, 200)
            items = missing.json()["items"]
            self.assertEqual([item["id"] for item in items], [newer["id"], own["id"]])
            self.assertTrue(all(item["resource"] is None for item in items))
            self.assertEqual(len(requests), 2)

            resource_response = httpx.Response(500)
            unavailable = client.get(
                "/api/v1/reservations", headers={"Authorization": "Bearer existing-token"},
            )
            self.assertEqual(unavailable.status_code, 503)
            self.assertTrue(unavailable.json()["detail"]["retryable"])

        self.assertEqual(self._counts(), (3, 3))

    def test_room_booking_saves_both_records_and_deadline(self):
        result = self._book()

        self.assertEqual(result["userId"], "7")
        self.assertEqual(result["resourceId"], "1")
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(self._counts(), (1, 1))

        with self.engine.connect() as connection:
            self.assertTrue(connection.scalar(text(
                "SELECT booking_notification_pending FROM reservations"
            )))
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations"
            ))
        self.assertEqual(
            deadline, START + timedelta(minutes=15)
        )
        self.lookup.assert_called_once_with(1)

    def _assert_first_checkin_boundary(self, moment, *, deadline=None, error_code=None):
        result = self._book()
        reservation_id = int(result["id"])
        if deadline is not None:
            # A nondefault stored deadline catches accidental recomputation.
            with self.engine.begin() as connection:
                connection.execute(text(
                    "UPDATE reservations SET checkin_deadline = :deadline WHERE id = :id"
                ), {"deadline": deadline, "id": reservation_id})

        def snapshot():
            with self.engine.connect() as connection:
                return tuple(
                    connection.execute(text(
                        f"SELECT * FROM {table} ORDER BY id"
                    )).mappings().all()
                    for table in ("reservations", "resource_allocations", "check_ins")
                )

        before = snapshot()
        self.lookup.reset_mock()
        self.service.datetime.now.return_value = moment

        with Session(self.engine) as session:
            if error_code is not None:
                with self.assertRaises(HTTPException) as caught:
                    self.service.check_in_reservation(
                        session, 7, reservation_id, "room:1", get_resource=self.lookup,
                    )
                self.assertEqual(caught.exception.status_code, 409)
                self.assertEqual(caught.exception.detail["code"], error_code)
            else:
                response = self.service.check_in_reservation(
                    session, 7, reservation_id, "room:1", get_resource=self.lookup,
                )
                self.assertEqual(response, {
                    "id": str(reservation_id),
                    "status": "ACTIVE",
                    "checkedInAt": moment.isoformat().replace("+00:00", "Z"),
                })
            self.assertFalse(session.in_transaction())

        self.lookup.assert_called_once_with(1)
        after = snapshot()
        if error_code is not None:
            self.assertEqual(after, before)
            return

        self.assertEqual(len(after[0]), 1)
        self.assertEqual(after[0][0]["status"], "ACTIVE")
        self.assertEqual(
            after[0][0]["checkin_deadline"], before[0][0]["checkin_deadline"],
        )
        self.assertIsNone(after[0][0]["released_at"])
        self.assertEqual(len(after[1]), 1)
        self.assertEqual(after[1], before[1])
        self.assertIsNone(after[1][0]["released_at"])
        self.assertEqual(len(after[2]), 1)
        self.assertEqual(after[2][0]["reservation_id"], reservation_id)
        self.assertEqual(after[2][0]["checked_in_at"], moment)
        self.assertEqual(after[2][0]["method"], "QR")

    def test_first_checkin_accepts_exact_start(self):
        self._assert_first_checkin_boundary(START)

    def test_first_checkin_accepts_just_before_stored_deadline(self):
        deadline = START + timedelta(minutes=10)
        self._assert_first_checkin_boundary(
            deadline - timedelta(microseconds=1), deadline=deadline,
        )

    def test_first_checkin_rejects_just_before_start_without_changes(self):
        self._assert_first_checkin_boundary(
            START - timedelta(microseconds=1), error_code="CHECKIN_NOT_STARTED",
        )

    def test_first_checkin_rejects_exact_stored_deadline_without_changes(self):
        deadline = START + timedelta(minutes=10)
        self._assert_first_checkin_boundary(
            deadline, deadline=deadline, error_code="CHECKIN_WINDOW_CLOSED",
        )

    def test_first_checkin_rejects_after_stored_deadline_without_changes(self):
        deadline = START + timedelta(minutes=10)
        self._assert_first_checkin_boundary(
            deadline + timedelta(microseconds=1), deadline=deadline,
            error_code="CHECKIN_WINDOW_CLOSED",
        )

    def test_first_checkin_resource_callback_crossing_deadline_leaves_rows_unchanged(self):
        booking = self._book()
        before = self._checkin_rejection_snapshot()
        deadline = before[0][0]["checkin_deadline"]
        self.service.datetime.now.return_value = deadline - timedelta(microseconds=1)
        self.service.datetime.now.reset_mock()
        self.lookup.reset_mock()
        resource = self.lookup.return_value

        def delayed_resource(resource_id):
            self.assertEqual(resource_id, 1)
            self.service.datetime.now.assert_not_called()
            self.service.datetime.now.return_value = deadline
            return resource

        self.lookup.side_effect = delayed_resource

        self._assert_checkin_rejected(
            booking["id"], 409, "CHECKIN_WINDOW_CLOSED",
        )

        self.lookup.assert_called_once_with(1)
        self.service.datetime.now.assert_called_once_with(UTC)
        self.assertEqual(self._checkin_rejection_snapshot(), before)

    def _checkin_rejection_snapshot(self):
        with self.engine.connect() as connection:
            return tuple(
                connection.execute(text(
                    f"SELECT * FROM {table} ORDER BY id"
                )).mappings().all()
                for table in ("reservations", "resource_allocations", "check_ins")
            )

    def _assert_checkin_rejected(
        self, reservation_id, status_code, code, *, user_id=7, payload="room:1",
    ):
        before = self._checkin_rejection_snapshot()
        with Session(self.engine) as session:
            with self.assertRaises(HTTPException) as caught:
                self.service.check_in_reservation(
                    session, user_id, int(reservation_id), payload,
                    get_resource=self.lookup,
                )
            self.assertFalse(session.in_transaction())
        # Check storage even when the status/code assertion subsequently fails.
        self.assertEqual(self._checkin_rejection_snapshot(), before)
        self.assertEqual(
            (caught.exception.status_code, caught.exception.detail["code"]),
            (status_code, code),
        )
        return caught.exception

    def test_checkin_rejects_missing_or_other_owner_without_changes(self):
        booking = self._book()
        self.lookup.reset_mock()
        self.service.datetime.now.return_value = START
        for reservation_id, user_id in ((booking["id"], 8), (999999, 7)):
            with self.subTest(reservation_id=reservation_id, user_id=user_id):
                self._assert_checkin_rejected(
                    reservation_id, 404, "RESERVATION_NOT_FOUND", user_id=user_id,
                )
                self.lookup.assert_not_called()

    def test_checkin_rejects_malformed_qr_without_changes(self):
        booking = self._book()
        self.lookup.reset_mock()
        self.service.datetime.now.return_value = START
        for payload in ("", "room:01", "room:0", "room:9223372036854775808", "room:1 "):
            with self.subTest(payload=payload):
                self._assert_checkin_rejected(
                    booking["id"], 422, "INVALID_ROOM_QR", payload=payload,
                )
                self.lookup.assert_not_called()

    def test_checkin_rejects_wrong_room_qr_without_changes(self):
        booking = self._book()
        self.lookup.reset_mock()
        self.service.datetime.now.return_value = START
        self._assert_checkin_rejected(
            booking["id"], 409, "ROOM_QR_MISMATCH", payload="room:2",
        )
        self.lookup.assert_not_called()

    def test_checkin_rejects_equipment_without_changes(self):
        self.lookup.return_value = self.service.BookingResource(
            id=1, status="ACTIVE", kind="EQUIPMENT",
        )
        booking = self._book()
        # Keep the real equipment fixture: booking stores no room deadline.
        before = self._checkin_rejection_snapshot()
        self.assertIsNone(before[0][0]["checkin_deadline"])
        self.lookup.reset_mock()
        self.service.datetime.now.return_value = START
        self._assert_checkin_rejected(booking["id"], 409, "RESOURCE_NOT_ROOM")

    def test_checkin_rejects_inactive_resources_without_changes(self):
        booking = self._book()
        self.service.datetime.now.return_value = START
        for status, code in (
            ("DISABLED", "ROOM_DISABLED"),
            ("MAINTENANCE", "ROOM_UNAVAILABLE"),
            ("RETIRED", "ROOM_UNAVAILABLE"),
        ):
            with self.subTest(status=status):
                self.lookup.reset_mock()
                self.lookup.return_value = self.service.BookingResource(
                    id=1, status=status, kind="ROOM",
                )
                self._assert_checkin_rejected(booking["id"], 409, code)
                self.lookup.assert_called_once_with(1)

    def test_checkin_rejects_missing_resource_without_changes(self):
        booking = self._book()
        self.lookup.reset_mock()
        self.lookup.return_value = None
        self.service.datetime.now.return_value = START
        self._assert_checkin_rejected(booking["id"], 404, "RESOURCE_NOT_FOUND")
        self.lookup.assert_called_once_with(1)

    def test_checkin_rejects_resource_api_failure_without_changes(self):
        from app.resources import resource_service_unavailable

        booking = self._book()
        self.lookup.reset_mock()
        error = resource_service_unavailable()
        self.lookup.side_effect = error
        self.service.datetime.now.return_value = START

        caught = self._assert_checkin_rejected(
            booking["id"], 503, "RESOURCE_SERVICE_UNAVAILABLE",
        )

        self.assertIs(caught, error)
        self.assertTrue(caught.detail["retryable"])
        self.assertEqual(caught.headers["Retry-After"], "5")
        self.lookup.assert_called_once_with(1)

    def test_checkin_rejects_ineligible_states_without_changes(self):
        statuses = ("AWAITING_CHECKIN", "ACTIVE", "COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED")
        for index, status in enumerate(statuses):
            with self.subTest(status=status):
                self.service.datetime.now.return_value = NOW
                start = START + timedelta(hours=index)
                booking = self._book(start=start, end=start + timedelta(hours=1))
                held = status in ("AWAITING_CHECKIN", "ACTIVE")
                moment = start + timedelta(hours=1)
                # Commit lifecycle timestamps and terminal allocation release
                # together, preserving the real deferred database constraints.
                with self.engine.begin() as connection:
                    connection.execute(text(
                        "UPDATE reservations SET status = :status, "
                        "cancelled_at = :cancelled_at, no_show_at = :no_show_at, "
                        "completed_at = :completed_at, released_at = :released_at "
                        "WHERE id = :id"
                    ), {
                        "id": int(booking["id"]), "status": status,
                        "cancelled_at": start - timedelta(minutes=1) if status == "CANCELLED" else None,
                        "no_show_at": start + timedelta(minutes=15) if status == "NO_SHOW" else None,
                        "completed_at": moment if status == "COMPLETED" else None,
                        "released_at": None if held else moment,
                    })
                    if not held:
                        connection.execute(text(
                            "UPDATE resource_allocations SET released_at = :moment "
                            "WHERE reservation_id = :id"
                        ), {"moment": moment, "id": int(booking["id"])})
                self.assertEqual(self._checkin_rejection_snapshot()[2], [])
                self.lookup.reset_mock()
                self.service.datetime.now.return_value = start

                self._assert_checkin_rejected(
                    booking["id"], 409, "RESERVATION_NOT_CHECKIN_ELIGIBLE",
                )

                self.lookup.assert_not_called()

    def test_checkin_missing_room_deadline_returns_internal_error_without_changes(self):
        booking = self._book()
        with self.engine.begin() as connection:
            connection.execute(text(
                "UPDATE reservations SET checkin_deadline = NULL WHERE id = :id"
            ), {"id": int(booking["id"])})
        self.lookup.reset_mock()
        self.service.datetime.now.return_value = START

        error = self._assert_checkin_rejected(booking["id"], 500, "INTERNAL_ERROR")

        self.assertEqual(error.detail, {
            "code": "INTERNAL_ERROR",
            "message": "Something went wrong. Please try again.",
            "fieldErrors": [],
        })
        self.lookup.assert_called_once_with(1)

    def test_checkin_broken_allocation_returns_internal_error_and_rolls_back(self):
        booking = self._book()
        before = self._checkin_rejection_snapshot()
        self.service.datetime.now.return_value = START
        for statement in (
            "DELETE FROM resource_allocations WHERE reservation_id = :id",
            "UPDATE resource_allocations SET released_at = :now WHERE reservation_id = :id",
        ):
            with self.subTest(statement=statement):
                parameters = {"id": int(booking["id"]), "now": START}
                # Neither invalid allocation fixture can be committed. Prove
                # the production deferred constraint rejects it, then exercise
                # check-in against the permitted intermediate transaction state.
                with Session(self.engine) as session:
                    session.execute(text(statement), parameters)
                    with self.assertRaises(IntegrityError) as invalid_commit:
                        session.commit()
                    self.assertEqual(invalid_commit.exception.orig.sqlstate, "23514")
                    self.assertEqual(
                        invalid_commit.exception.orig.diag.constraint_name,
                        "ck_reservations_allocation_state",
                    )
                    session.rollback()
                self.assertEqual(self._checkin_rejection_snapshot(), before)
                self.lookup.reset_mock()

                with Session(self.engine) as session:
                    session.execute(text(statement), parameters)
                    with self.assertRaises(HTTPException) as caught:
                        self.service.check_in_reservation(
                            session, 7, int(booking["id"]), "room:1",
                            get_resource=self.lookup,
                        )
                    self.assertFalse(session.in_transaction())

                self.assertEqual(self._checkin_rejection_snapshot(), before)
                self.assertEqual(caught.exception.status_code, 500)
                self.assertEqual(caught.exception.detail, {
                    "code": "INTERNAL_ERROR",
                    "message": "Something went wrong. Please try again.",
                    "fieldErrors": [],
                })
                self.lookup.assert_called_once_with(1)

    def test_checkin_inconsistent_stored_repeat_states_return_internal_error_without_changes(self):
        for index, status in enumerate(("CONFIRMED", "AWAITING_CHECKIN", "CANCELLED", "NO_SHOW")):
            with self.subTest(status=status):
                self.service.datetime.now.return_value = NOW
                start = START + timedelta(hours=index)
                booking = self._book(start=start, end=start + timedelta(hours=1))
                accepted_time = start + timedelta(minutes=1)
                self.service.datetime.now.return_value = accepted_time
                with Session(self.engine) as session:
                    self.service.check_in_reservation(
                        session, 7, int(booking["id"]), "room:1",
                        get_resource=self.lookup,
                    )

                # These inconsistent historical pairings are allowed by the
                # schema. Keep lifecycle timestamps and allocation release
                # consistent so every production constraint remains enabled.
                terminal = status in ("CANCELLED", "NO_SHOW")
                with self.engine.begin() as connection:
                    connection.execute(text(
                        "UPDATE reservations SET status = :status, "
                        "cancelled_at = :cancelled_at, no_show_at = :no_show_at, "
                        "released_at = :released_at WHERE id = :id"
                    ), {
                        "id": int(booking["id"]), "status": status,
                        "cancelled_at": start - timedelta(minutes=1) if status == "CANCELLED" else None,
                        "no_show_at": start + timedelta(minutes=15) if status == "NO_SHOW" else None,
                        "released_at": start + timedelta(minutes=15) if terminal else None,
                    })
                    if terminal:
                        connection.execute(text(
                            "UPDATE resource_allocations SET released_at = :now "
                            "WHERE reservation_id = :id"
                        ), {"id": int(booking["id"]), "now": start + timedelta(minutes=15)})
                    self.assertEqual(connection.scalar(text(
                        "SELECT checked_in_at FROM check_ins WHERE reservation_id = :id"
                    ), {"id": int(booking["id"])}), accepted_time)
                self.lookup.reset_mock()

                error = self._assert_checkin_rejected(booking["id"], 500, "INTERNAL_ERROR")

                self.assertEqual(error.detail, {
                    "code": "INTERNAL_ERROR",
                    "message": "Something went wrong. Please try again.",
                    "fieldErrors": [],
                })
                self.lookup.assert_not_called()

    def _successful_room_checkin(self, *, status="ACTIVE"):
        booking = self._book()
        original_time = START + timedelta(minutes=1, microseconds=123456)
        self.service.datetime.now.return_value = original_time
        with Session(self.engine) as session:
            self.service.check_in_reservation(
                session, 7, int(booking["id"]), "room:1", get_resource=self.lookup,
            )
        if status != "ACTIVE":
            # Terminal states retain check-in history and release capacity in
            # the same transaction, satisfying deferred allocation constraints.
            with self.engine.begin() as connection:
                connection.execute(text(
                    "UPDATE reservations SET status = :status, "
                    "completed_at = :completed_at, released_at = :released_at "
                    "WHERE id = :id"
                ), {
                    "id": int(booking["id"]), "status": status,
                    "completed_at": END if status == "COMPLETED" else None,
                    "released_at": END,
                })
                connection.execute(text(
                    "UPDATE resource_allocations SET released_at = :released_at "
                    "WHERE reservation_id = :id"
                ), {"released_at": END, "id": int(booking["id"])})
        return booking, original_time

    def _assert_checkin_repeat(
        self, booking, original_time, moment, *, status="ACTIVE", user_id=7,
        payload="room:1", error=None,
    ):
        from app.resources import resource_service_unavailable

        before = self._checkin_rejection_snapshot()
        self.assertEqual(len(before[2]), 1)
        self.assertEqual(before[2][0]["checked_in_at"], original_time)
        self.lookup.reset_mock()
        self.lookup.side_effect = resource_service_unavailable()
        self.service.datetime.now.return_value = moment
        statements = []

        def record_statement(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_statement)
        try:
            if error is not None:
                self._assert_checkin_rejected(
                    booking["id"], error[0], error[1], user_id=user_id, payload=payload,
                )
            else:
                with Session(self.engine) as session:
                    response = self.service.check_in_reservation(
                        session, user_id, int(booking["id"]), payload,
                        get_resource=self.lookup,
                    )
                    self.assertFalse(session.in_transaction())
                self.assertEqual(response, {
                    "id": booking["id"], "status": status,
                    "checkedInAt": original_time.isoformat().replace("+00:00", "Z"),
                })
        finally:
            event.remove(self.engine, "before_cursor_execute", record_statement)

        self.lookup.assert_not_called()
        self.assertTrue(statements)
        # Restrict every executed statement to reads, catching writes even if
        # they set existing values or are rolled back and evade row snapshots.
        self.assertTrue(
            all(statement.lstrip().upper().startswith("SELECT") for statement in statements),
            statements,
        )
        self.assertEqual(self._checkin_rejection_snapshot(), before)

    def test_checkin_repeat_active_before_deadline_preserves_success(self):
        booking, original_time = self._successful_room_checkin()
        self._assert_checkin_repeat(
            booking, original_time, START + timedelta(minutes=14),
        )

    def test_checkin_repeat_active_at_and_after_deadline_preserves_success(self):
        booking, original_time = self._successful_room_checkin()
        for moment in (
            START + timedelta(minutes=15),
            START + timedelta(minutes=15, microseconds=1),
        ):
            with self.subTest(moment=moment):
                self._assert_checkin_repeat(booking, original_time, moment)

    def test_checkin_repeat_completed_returns_current_status_without_writes(self):
        booking, original_time = self._successful_room_checkin(status="COMPLETED")
        self._assert_checkin_repeat(
            booking, original_time, END + timedelta(minutes=1), status="COMPLETED",
        )

    def test_checkin_repeat_expired_returns_current_status_without_writes(self):
        booking, original_time = self._successful_room_checkin(status="EXPIRED")
        self._assert_checkin_repeat(
            booking, original_time, END + timedelta(minutes=1), status="EXPIRED",
        )

    def test_checkin_repeat_rejects_other_owner_without_writes(self):
        booking, original_time = self._successful_room_checkin()
        self._assert_checkin_repeat(
            booking, original_time, END, user_id=8,
            error=(404, "RESERVATION_NOT_FOUND"),
        )

    def test_checkin_repeat_rejects_malformed_qr_without_writes(self):
        booking, original_time = self._successful_room_checkin()
        for payload in ("", "room:01", "room:9223372036854775808"):
            with self.subTest(payload=payload):
                self._assert_checkin_repeat(
                    booking, original_time, END, payload=payload,
                    error=(422, "INVALID_ROOM_QR"),
                )

    def test_checkin_repeat_rejects_wrong_room_without_writes(self):
        booking, original_time = self._successful_room_checkin()
        self._assert_checkin_repeat(
            booking, original_time, END, payload="room:2",
            error=(409, "ROOM_QR_MISMATCH"),
        )

    def _wait_for_checkin_blocker(self, waiter_pid, blocker_pid):
        # Observe the actual dependency instead of assuming a scheduling delay
        # means the other transaction has reached its locking query.
        timeout = time.monotonic() + 5
        with self.engine.connect() as connection:
            while time.monotonic() < timeout:
                blocked = connection.scalar(text(
                    "SELECT :blocker = ANY(pg_blocking_pids(:waiter))"
                ), {"blocker": blocker_pid, "waiter": waiter_pid})
                if blocked:
                    return
        self.fail("Expected transaction did not block on the lock holder")

    def _assert_atomic_checkin_success(self, booking, original_time, original_allocations):
        reservations, allocations, check_ins = self._checkin_rejection_snapshot()
        self.assertEqual(len(reservations), 1)
        self.assertEqual(reservations[0]["status"], "ACTIVE")
        self.assertIsNone(reservations[0]["no_show_at"])
        self.assertIsNone(reservations[0]["released_at"])
        self.assertEqual(allocations, original_allocations)
        self.assertEqual(len(allocations), 1)
        self.assertIsNone(allocations[0]["released_at"])
        self.assertEqual(len(check_ins), 1)
        self.assertEqual(check_ins[0]["reservation_id"], int(booking["id"]))
        self.assertEqual(check_ins[0]["method"], "QR")
        self.assertEqual(check_ins[0]["checked_in_at"], original_time)
        return {
            "id": booking["id"], "status": "ACTIVE",
            "checkedInAt": original_time.isoformat().replace("+00:00", "Z"),
        }

    def test_checkin_atomic_failure_after_flush_rolls_back_and_can_retry(self):
        from app.models import CheckIn, Reservation

        booking = self._book()
        reservation_id = int(booking["id"])
        before = self._checkin_rejection_snapshot()
        self.service.datetime.now.return_value = START

        with Session(self.engine) as session:
            def fail_after_flush():
                session.flush()
                self.assertEqual(session.scalar(select(Reservation.status).where(
                    Reservation.id == reservation_id,
                )), "ACTIVE")
                self.assertIsNotNone(session.scalar(select(CheckIn.id).where(
                    CheckIn.reservation_id == reservation_id,
                )))
                raise RuntimeError("Injected failure after flush")

            with patch.object(session, "commit", side_effect=fail_after_flush):
                with self.assertRaisesRegex(RuntimeError, "Injected failure after flush"):
                    self.service.check_in_reservation(
                        session, 7, reservation_id, "room:1", get_resource=self.lookup,
                    )
            self.assertFalse(session.in_transaction())
            self.assertEqual(self._checkin_rejection_snapshot(), before)

            accepted_time = START + timedelta(minutes=2, microseconds=123456)
            self.service.datetime.now.return_value = accepted_time
            response = self.service.check_in_reservation(
                session, 7, reservation_id, "room:1", get_resource=self.lookup,
            )
            self.assertFalse(session.in_transaction())
        self.assertEqual(response, self._assert_atomic_checkin_success(
            booking, accepted_time, before[1],
        ))

    def test_checkin_atomic_deferred_commit_failure_rolls_back_and_can_retry(self):
        booking = self._book()
        before = self._checkin_rejection_snapshot()
        self.service.datetime.now.return_value = START

        # Inject a real deferred PostgreSQL failure: explicit flush succeeds,
        # and the constraint raises only when the actual COMMIT is attempted.
        with self.engine.begin() as connection:
            connection.execute(text("""
                CREATE FUNCTION fail_checkin_commit() RETURNS trigger
                LANGUAGE plpgsql AS $$ BEGIN
                    RAISE EXCEPTION 'Injected deferred check-in failure'
                    USING ERRCODE = '23514';
                END $$;
                CREATE CONSTRAINT TRIGGER fail_checkin_commit
                AFTER INSERT ON check_ins DEFERRABLE INITIALLY DEFERRED
                FOR EACH ROW EXECUTE FUNCTION fail_checkin_commit();
            """))
        try:
            with Session(self.engine) as session:
                real_commit = session.commit

                def flush_then_commit():
                    session.flush()
                    real_commit()

                with patch.object(session, "commit", side_effect=flush_then_commit):
                    with self.assertRaises(IntegrityError) as caught:
                        self.service.check_in_reservation(
                            session, 7, int(booking["id"]), "room:1",
                            get_resource=self.lookup,
                        )
                self.assertEqual(caught.exception.orig.sqlstate, "23514")
                self.assertFalse(session.in_transaction())
            self.assertEqual(self._checkin_rejection_snapshot(), before)
        finally:
            with self.engine.begin() as connection:
                connection.execute(text("DROP TRIGGER fail_checkin_commit ON check_ins"))
                connection.execute(text("DROP FUNCTION fail_checkin_commit()"))

        accepted_time = START + timedelta(minutes=2, microseconds=123456)
        self.service.datetime.now.return_value = accepted_time
        with Session(self.engine) as session:
            response = self.service.check_in_reservation(
                session, 7, int(booking["id"]), "room:1", get_resource=self.lookup,
            )
            self.assertFalse(session.in_transaction())
        self.assertEqual(response, self._assert_atomic_checkin_success(
            booking, accepted_time, before[1],
        ))

    def test_checkin_atomic_simultaneous_scans_store_one_original_timestamp(self):
        booking = self._book()
        before = self._checkin_rejection_snapshot()
        accepted_time = START + timedelta(minutes=1, microseconds=123456)
        self.service.datetime.now.return_value = accepted_time
        self.lookup.reset_mock()
        ready = [Event(), Event()]
        barrier = Barrier(2)
        before_commit, release = Event(), Event()
        pids = [None, None]
        writers = []

        def scan(index):
            with Session(self.engine) as session:
                pids[index] = session.scalar(text("SELECT pg_backend_pid()"))
                ready[index].set()
                real_commit = session.commit

                def pause_writer_commit():
                    writes = bool(session.new or session.dirty)
                    session.flush()
                    if writes:
                        writers.append(index)
                        before_commit.set()
                        self.assertTrue(release.wait(8), "Writer was not released")
                    real_commit()

                barrier.wait(timeout=5)
                with patch.object(session, "commit", side_effect=pause_writer_commit):
                    response = self.service.check_in_reservation(
                        session, 7, int(booking["id"]), "room:1", get_resource=self.lookup,
                    )
                self.assertFalse(session.in_transaction())
                return response

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(scan, index) for index in range(2)]
            try:
                self.assertTrue(all(signal.wait(5) for signal in ready))
                self.assertTrue(before_commit.wait(5))
                self.assertEqual(len(writers), 1)
                self._wait_for_checkin_blocker(pids[1 - writers[0]], pids[writers[0]])
            finally:
                release.set()
            results = [future.result(timeout=15) for future in futures]

        expected = self._assert_atomic_checkin_success(booking, accepted_time, before[1])
        self.assertEqual(results, [expected, expected])
        self.assertEqual(len(writers), 1)
        self.lookup.assert_called_once_with(1)

    def test_checkin_atomic_wins_worker_waits_and_skips(self):
        from app.modules.reservations.no_show import mark_no_show

        booking = self._book()
        before = self._checkin_rejection_snapshot()
        deadline = before[0][0]["checkin_deadline"]
        accepted_time = deadline - timedelta(microseconds=1)
        self.service.datetime.now.return_value = accepted_time
        self.lookup.reset_mock()
        before_commit, release, worker_started = Event(), Event(), Event()
        pids = {}

        def scan():
            with Session(self.engine) as session:
                pids["scan"] = session.scalar(text("SELECT pg_backend_pid()"))
                real_commit = session.commit

                def pause_commit():
                    session.flush()
                    before_commit.set()
                    self.assertTrue(release.wait(8), "Check-in was not released")
                    real_commit()

                with patch.object(session, "commit", side_effect=pause_commit):
                    response = self.service.check_in_reservation(
                        session, 7, int(booking["id"]), "room:1", get_resource=self.lookup,
                    )
                self.assertFalse(session.in_transaction())
                return response

        def worker():
            with Session(self.engine) as session:
                pids["worker"] = session.scalar(text("SELECT pg_backend_pid()"))
                worker_started.set()
                changed = mark_no_show(session, int(booking["id"]), deadline)
                self.assertFalse(session.in_transaction())
                return changed

        with ThreadPoolExecutor(max_workers=2) as pool:
            checkin_future = pool.submit(scan)
            try:
                self.assertTrue(before_commit.wait(5))
                worker_future = pool.submit(worker)
                self.assertTrue(worker_started.wait(5))
                self._wait_for_checkin_blocker(pids["worker"], pids["scan"])
            finally:
                release.set()
            response = checkin_future.result(timeout=15)
            self.assertFalse(worker_future.result(timeout=15))

        self.assertEqual(response, self._assert_atomic_checkin_success(
            booking, accepted_time, before[1],
        ))
        self.lookup.assert_called_once_with(1)

    def test_checkin_atomic_worker_wins_waiting_scan_reloads_no_show(self):
        from app.models import Reservation
        from app.modules.reservations.no_show import mark_no_show

        booking = self._book()
        before = self._checkin_rejection_snapshot()
        deadline = before[0][0]["checkin_deadline"]
        self.service.datetime.now.return_value = deadline
        self.lookup.reset_mock()
        before_commit, release, scan_started = Event(), Event(), Event()
        pids = {}

        def worker():
            with Session(self.engine) as session:
                pids["worker"] = session.scalar(text("SELECT pg_backend_pid()"))
                real_commit = session.commit

                def pause_commit():
                    session.flush()
                    before_commit.set()
                    self.assertTrue(release.wait(8), "Worker was not released")
                    real_commit()

                with patch.object(session, "commit", side_effect=pause_commit):
                    changed = mark_no_show(session, int(booking["id"]), deadline)
                self.assertFalse(session.in_transaction())
                return changed

        def scan():
            with Session(self.engine) as session:
                # Keep a stale identity-map instance; the locked query must
                # refresh it after the worker's transaction commits.
                reservation = session.get(Reservation, int(booking["id"]))
                self.assertEqual(reservation.status, "CONFIRMED")
                pids["scan"] = session.scalar(text("SELECT pg_backend_pid()"))
                scan_started.set()
                with self.assertRaises(HTTPException) as caught:
                    self.service.check_in_reservation(
                        session, 7, int(booking["id"]), "room:1", get_resource=self.lookup,
                    )
                self.assertFalse(session.in_transaction())
                return caught.exception

        with ThreadPoolExecutor(max_workers=2) as pool:
            worker_future = pool.submit(worker)
            try:
                self.assertTrue(before_commit.wait(5))
                scan_future = pool.submit(scan)
                self.assertTrue(scan_started.wait(5))
                self._wait_for_checkin_blocker(pids["scan"], pids["worker"])
            finally:
                release.set()
            self.assertTrue(worker_future.result(timeout=15))
            error = scan_future.result(timeout=15)

        self.assertEqual(
            (error.status_code, error.detail["code"]),
            (409, "RESERVATION_NOT_CHECKIN_ELIGIBLE"),
        )
        reservations, allocations, check_ins = self._checkin_rejection_snapshot()
        self.assertEqual(reservations[0]["status"], "NO_SHOW")
        self.assertEqual(reservations[0]["no_show_at"], deadline)
        self.assertEqual(reservations[0]["released_at"], deadline)
        self.assertEqual(allocations[0], {**before[1][0], "released_at": deadline})
        self.assertEqual(check_ins, [])
        self.lookup.assert_not_called()

    def test_checkin_atomic_lock_wait_crossing_deadline_rejects_without_changes(self):
        from app.models import Reservation

        booking = self._book()
        before = self._checkin_rejection_snapshot()
        deadline = before[0][0]["checkin_deadline"]
        self.service.datetime.now.return_value = deadline - timedelta(microseconds=1)
        self.service.datetime.now.reset_mock()
        self.lookup.reset_mock()
        started = Event()
        pids = {}

        def scan():
            with Session(self.engine) as session:
                pids["scan"] = session.scalar(text("SELECT pg_backend_pid()"))
                started.set()
                with self.assertRaises(HTTPException) as caught:
                    self.service.check_in_reservation(
                        session, 7, int(booking["id"]), "room:1", get_resource=self.lookup,
                    )
                self.assertFalse(session.in_transaction())
                return caught.exception

        with Session(self.engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
            blocker_pid = blocker.scalar(text("SELECT pg_backend_pid()"))
            blocker.scalar(select(Reservation).where(
                Reservation.id == int(booking["id"]),
            ).with_for_update())
            future = pool.submit(scan)
            try:
                self.assertTrue(started.wait(5))
                self._wait_for_checkin_blocker(pids["scan"], blocker_pid)
                self.service.datetime.now.assert_not_called()
                self.lookup.assert_not_called()
                self.service.datetime.now.return_value = deadline
            finally:
                blocker.rollback()
            error = future.result(timeout=15)

        self.assertEqual(
            (error.status_code, error.detail["code"]), (409, "CHECKIN_WINDOW_CLOSED"),
        )
        self.assertEqual(self._checkin_rejection_snapshot(), before)
        self.lookup.assert_called_once_with(1)
        self.service.datetime.now.assert_called_once_with(UTC)

    def _checkin_http_client(self):
        from app.auth import get_backend_client
        from app.core.config import get_settings
        from app.core.db import get_db
        from app.main import app

        requests = []
        backend = {
            "account": httpx.Response(200, json={"id": "17", "role": "student"}),
            "resource": httpx.Response(200, json={
                "id": "1", "kind": "ROOM", "status": "ACTIVE",
            }),
        }

        def handler(request):
            requests.append(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            if request.url.path == "/api/v1/users/me":
                return backend["account"]
            self.assertEqual(request.url.path, "/api/v1/resources/1")
            return backend["resource"]

        def database():
            with Session(self.engine, autoflush=False) as session:
                yield session

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        # Real route, context, adapters, service, and migrated PostgreSQL storage.
        # Only backend HTTP responses are simulated; get_db uses the isolated DB.
        app.dependency_overrides = {
            get_db: database,
            get_settings: lambda: self.settings,
            get_backend_client: lambda: backend_client,
        }
        client = self.enterContext(TestClient(app))
        return client, requests, backend

    def test_checkin_http_postgres_first_success(self):
        booking = self._book(user_id=17)
        before = self._checkin_rejection_snapshot()
        client, requests, _backend = self._checkin_http_client()
        accepted_time = START + timedelta(minutes=1, microseconds=123456)
        self.service.datetime.now.return_value = accepted_time

        response = client.post(
            f"/api/v1/reservations/{booking['id']}/check-in",
            json={"qrPayload": "room:1"},
            headers={"Authorization": "Bearer existing-token"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json(), self._assert_atomic_checkin_success(
            booking, accepted_time, before[1],
        ))
        self.assertEqual(
            [request.url.path for request in requests],
            ["/api/v1/users/me", "/api/v1/resources/1"],
        )

    def test_checkin_http_postgres_late_repeat_preserves_original_success(self):
        booking = self._book(user_id=17)
        client, requests, backend = self._checkin_http_client()
        accepted_time = START + timedelta(minutes=1, microseconds=123456)
        self.service.datetime.now.return_value = accepted_time
        url = f"/api/v1/reservations/{booking['id']}/check-in"
        headers = {"Authorization": "Bearer existing-token"}
        first = client.post(url, json={"qrPayload": "room:1"}, headers=headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.headers["Cache-Control"], "no-store")
        expected = {
            "id": booking["id"], "status": "ACTIVE",
            "checkedInAt": accepted_time.isoformat().replace("+00:00", "Z"),
        }
        self.assertEqual(first.json(), expected)
        before = self._checkin_rejection_snapshot()
        self.assertEqual(len(before[2]), 1)
        requests.clear()
        backend["resource"] = httpx.Response(503)
        self.service.datetime.now.return_value = END
        statements = []

        def record_statement(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_statement)
        try:
            repeat = client.post(url, json={"qrPayload": "room:1"}, headers=headers)
        finally:
            event.remove(self.engine, "before_cursor_execute", record_statement)

        self.assertEqual(repeat.status_code, 200, repeat.text)
        self.assertEqual(repeat.headers["Cache-Control"], "no-store")
        self.assertEqual(repeat.json(), expected)
        self.assertEqual(
            [request.url.path for request in requests], ["/api/v1/users/me"],
        )
        self.assertTrue(statements)
        self.assertTrue(
            all(statement.lstrip().upper().startswith("SELECT") for statement in statements),
            statements,
        )
        self.assertEqual(self._checkin_rejection_snapshot(), before)

    def test_checkin_http_postgres_rejections_preserve_storage(self):
        booking = self._book(user_id=17)
        client, requests, backend = self._checkin_http_client()
        self.service.datetime.now.return_value = START
        url = f"/api/v1/reservations/{booking['id']}/check-in"
        for account_id, resource_status, expected_status, expected_code in (
            ("18", "ACTIVE", 404, "RESERVATION_NOT_FOUND"),
            ("17", "DISABLED", 409, "ROOM_DISABLED"),
        ):
            with self.subTest(account_id=account_id, resource_status=resource_status):
                backend["account"] = httpx.Response(200, json={
                    "id": account_id, "role": "student",
                })
                backend["resource"] = httpx.Response(200, json={
                    "id": "1", "kind": "ROOM", "status": resource_status,
                })
                requests.clear()
                before = self._checkin_rejection_snapshot()

                response = client.post(
                    url, json={"qrPayload": "room:1"},
                    headers={"Authorization": "Bearer existing-token"},
                )

                self.assertEqual(response.status_code, expected_status, response.text)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                detail = response.json()["detail"]
                self.assertEqual(detail["code"], expected_code)
                self.assertIsInstance(detail["message"], str)
                self.assertEqual(detail["fieldErrors"], [])
                self.assertEqual(self._checkin_rejection_snapshot(), before)
                paths = ["/api/v1/users/me"]
                if account_id == "17":
                    paths.append("/api/v1/resources/1")
                self.assertEqual([request.url.path for request in requests], paths)

    def test_mark_no_show_releases_an_overdue_room_booking(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            self.assertTrue(mark_no_show(session, reservation_id, deadline))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "NO_SHOW")
        self.assertEqual(reservation.no_show_at, deadline)
        self.assertEqual(reservation.released_at, deadline)
        self.assertEqual(allocation.released_at, deadline)

    def test_run_no_show_pass_releases_an_overdue_room_booking(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.worker import run_no_show_pass

        changed = run_no_show_pass(
            deadline,
            lambda: Session(self.engine),
        )

        self.assertEqual(changed, 1)

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "NO_SHOW")
        self.assertEqual(reservation.no_show_at, deadline)
        self.assertEqual(reservation.released_at, deadline)
        self.assertEqual(allocation.released_at, deadline)

    def test_run_no_show_pass_releases_at_saved_deadline_boundary(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.worker import run_no_show_pass

        def session_factory():
            return Session(self.engine)
        self.assertEqual(
            run_no_show_pass(
                deadline - timedelta(microseconds=1), session_factory,
            ),
            0,
        )

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

        self.assertEqual(run_no_show_pass(deadline, session_factory), 1)

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.no_show_at, deadline)
        self.assertEqual(reservation.released_at, deadline)
        self.assertEqual(allocation.released_at, deadline)

    def test_run_no_show_pass_skips_equipment_booking(self):
        room_booking = self._book()
        self.lookup.return_value = self.service.BookingResource(
            id=2,
            status="ACTIVE",
            kind="EQUIPMENT",
        )
        equipment_booking = self._book(resource_id=2)

        with self.engine.connect() as connection:
            room_deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": int(room_booking["id"])})

        from app.worker import run_no_show_pass

        as_of = room_deadline + timedelta(microseconds=1)
        changed = run_no_show_pass(as_of, lambda: Session(self.engine))

        self.assertEqual(changed, 1)

        with self.engine.connect() as connection:
            room_reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": int(room_booking["id"])}).one()
            room_allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": int(room_booking["id"])}).one()
            equipment_reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": int(equipment_booking["id"])}).one()
            equipment_allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": int(equipment_booking["id"])}).one()

        self.assertEqual(room_reservation.status, "NO_SHOW")
        self.assertEqual(room_reservation.no_show_at, as_of)
        self.assertEqual(room_reservation.released_at, as_of)
        self.assertEqual(room_allocation.released_at, as_of)
        self.assertEqual(equipment_reservation.status, "CONFIRMED")
        self.assertIsNone(equipment_reservation.no_show_at)
        self.assertIsNone(equipment_reservation.released_at)
        self.assertIsNone(equipment_allocation.released_at)

    def test_worker_restart_processes_booking_missed_while_stopped(self):
        first = self._book()
        first_id = int(first["id"])
        second_start = START + timedelta(hours=2)

        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE reservations "
                    "SET checkin_deadline = now() - interval '1 second' "
                    "WHERE id = :id"
                ),
                {"id": first_id},
            )

        processes = []

        def stop(process):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

        self.addCleanup(lambda: [stop(process) for process in processes])

        def start_worker():
            process = subprocess.Popen(
                [sys.executable, "-m", "app.worker"],
                cwd=ROOT,
                env={**os.environ, "DATABASE_URL": self.database_url},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            processes.append(process)
            return process

        def wait_for_no_show(reservation_id):
            timeout = time.monotonic() + 15
            while time.monotonic() < timeout:
                with self.engine.connect() as connection:
                    row = connection.execute(text(
                        "SELECT status, no_show_at, released_at "
                        "FROM reservations WHERE id = :id"
                    ), {"id": reservation_id}).one()
                if row.status == "NO_SHOW":
                    return row
                time.sleep(0.1)
            self.fail(f"Worker did not process reservation {reservation_id}")

        start_worker()
        first_state = wait_for_no_show(first_id)
        first_release = first_state.released_at
        stop(processes[0])

        second = self._book(start=second_start, end=second_start + timedelta(hours=1))
        second_id = int(second["id"])
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE reservations "
                    "SET checkin_deadline = now() - interval '1 second' "
                    "WHERE id = :id"
                ),
                {"id": second_id},
            )

        start_worker()
        second_state = wait_for_no_show(second_id)

        with self.engine.connect() as connection:
            first_after_restart = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": first_id}).one()
            second_allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": second_id}).one()

        self.assertEqual(first_state.status, "NO_SHOW")
        self.assertEqual(first_state.no_show_at, first_release)
        self.assertEqual(first_after_restart.status, "NO_SHOW")
        self.assertEqual(first_after_restart.no_show_at, first_state.no_show_at)
        self.assertEqual(first_after_restart.released_at, first_release)
        self.assertEqual(second_state.status, "NO_SHOW")
        self.assertEqual(second_state.no_show_at, second_state.released_at)
        self.assertEqual(second_allocation.released_at, second_state.released_at)

    def test_run_no_show_pass_continues_after_candidate_failure(self):
        bookings = [
            self._book(
                user_id=7 + offset,
                start=START + timedelta(hours=offset),
                end=START + timedelta(hours=offset + 1),
            )
            for offset in (0, 2, 4)
        ]
        reservation_ids = [int(booking["id"]) for booking in bookings]

        with self.engine.connect() as connection:
            deadlines = [
                connection.scalar(text(
                    "SELECT checkin_deadline FROM reservations WHERE id = :id"
                ), {"id": reservation_id})
                for reservation_id in reservation_ids
            ]

        from app import worker
        from app.modules.reservations.no_show import mark_no_show as real_mark_no_show

        def mark_middle_no_show(session, reservation_id, as_of):
            if reservation_id == reservation_ids[1]:
                raise RuntimeError("Simulated middle-candidate failure")
            return real_mark_no_show(session, reservation_id, as_of)

        with patch.object(worker, "mark_no_show", side_effect=mark_middle_no_show):
            with self.assertLogs("app.worker", level="ERROR") as logs:
                changed = worker.run_no_show_pass(
                    deadlines[-1],
                    lambda: Session(self.engine),
                )

        self.assertEqual(changed, 2)
        self.assertTrue(any(
            str(reservation_ids[1]) in message for message in logs.output
        ))

        with self.engine.connect() as connection:
            reservations = connection.execute(text(
                "SELECT id, status, no_show_at, released_at "
                "FROM reservations ORDER BY id"
            )).all()
            allocations = connection.execute(text(
                "SELECT reservation_id, released_at "
                "FROM resource_allocations WHERE reservation_id IS NOT NULL "
                "ORDER BY reservation_id"
            )).all()
            processing = connection.execute(text(
                "SELECT q.source_reservation_id, q.status, q.close_reason, "
                "a.start_time, a.end_time, a.released_at "
                "FROM queue_processing_operations q "
                "LEFT JOIN resource_allocations a ON a.queue_operation_id = q.id "
                "ORDER BY q.source_reservation_id"
            )).all()

        self.assertEqual(
            reservations,
            [
                (reservation_ids[0], "NO_SHOW", deadlines[-1], deadlines[-1]),
                (reservation_ids[1], "CONFIRMED", None, None),
                (reservation_ids[2], "NO_SHOW", deadlines[2], deadlines[2]),
            ],
        )
        self.assertEqual(
            allocations,
            [
                (reservation_ids[0], deadlines[-1]),
                (reservation_ids[1], None),
                (reservation_ids[2], deadlines[2]),
            ],
        )
        self.assertEqual(processing, [
            (reservation_ids[0], "CLOSED", "INTERVAL_ENDED", None, None, None),
            (reservation_ids[2], "PROCESSING", None, deadlines[2],
             START + timedelta(hours=5), None),
        ])

    def test_mark_no_show_failure_after_flush_rolls_back_both_records(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            def fail_commit():
                session.flush()
                raise RuntimeError("Simulated failure before commit")

            with patch.object(session, "commit", side_effect=fail_commit):
                with self.assertRaisesRegex(
                    RuntimeError, "Simulated failure before commit"
                ):
                    mark_no_show(session, reservation_id, deadline)
            self.assertFalse(session.in_transaction())

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "CONFIRMED")
        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

    def test_simultaneous_mark_no_show_has_one_winner(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        barrier = Barrier(2)

        def attempt():
            barrier.wait(timeout=10)
            with Session(self.engine) as session:
                return mark_no_show(session, reservation_id, deadline)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(attempt) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]

        self.assertEqual(sorted(results), [False, True])

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "NO_SHOW")
        self.assertIsNotNone(reservation.no_show_at)
        self.assertEqual(reservation.no_show_at, deadline)
        self.assertEqual(reservation.released_at, reservation.no_show_at)
        self.assertEqual(allocation.released_at, reservation.no_show_at)

    def test_mark_no_show_waits_for_check_in_transaction(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.models import CheckIn, Reservation
        from app.modules.reservations.no_show import mark_no_show

        no_show_pid = Event()
        pid_holder = []

        with Session(self.engine) as check_in_session:
            check_in_session.execute(
                select(Reservation)
                .where(Reservation.id == reservation_id)
                .with_for_update()
            )
            check_in_session.add(CheckIn(
                reservation_id=reservation_id,
                checked_in_at=deadline,
                method="QR",
            ))
            check_in_session.execute(
                text("UPDATE reservations SET status = 'ACTIVE' WHERE id = :id"),
                {"id": reservation_id},
            )
            check_in_session.flush()

            def attempt_no_show():
                with Session(self.engine) as session:
                    pid_holder.append(session.scalar(text("SELECT pg_backend_pid()")))
                    no_show_pid.set()
                    return mark_no_show(session, reservation_id, deadline)

            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(attempt_no_show)
                self.assertTrue(no_show_pid.wait(timeout=10))

                wait_deadline = time.monotonic() + 10
                while True:
                    with self.engine.connect() as connection:
                        waiting = connection.execute(text(
                            "SELECT wait_event_type "
                            "FROM pg_stat_activity "
                            "WHERE pid = :pid"
                        ), {"pid": pid_holder[0]}).scalar()
                    if waiting == "Lock":
                        break
                    if time.monotonic() >= wait_deadline:
                        check_in_session.rollback()
                        self.fail("No-show session did not wait on the reservation lock")

                check_in_session.commit()
                self.assertFalse(future.result(timeout=30))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "ACTIVE")
        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

    def test_retrying_mark_no_show_preserves_original_times(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            self.assertTrue(mark_no_show(session, reservation_id, deadline))

        with Session(self.engine) as session:
            self.assertFalse(mark_no_show(
                session, reservation_id, deadline + timedelta(minutes=1)
            ))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.no_show_at, deadline)
        self.assertEqual(reservation.released_at, deadline)
        self.assertEqual(allocation.released_at, deadline)

    def test_mark_no_show_skips_booking_with_check_in(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.models import CheckIn
        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            session.add(CheckIn(
                reservation_id=reservation_id,
                checked_in_at=deadline,
                method="QR",
            ))
            session.commit()

        with Session(self.engine) as session:
            self.assertFalse(mark_no_show(session, reservation_id, deadline))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "CONFIRMED")
        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

    def test_mark_no_show_skips_before_checkin_deadline(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            self.assertFalse(mark_no_show(
                session, reservation_id, deadline - timedelta(microseconds=1)
            ))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "CONFIRMED")
        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

    def test_mark_no_show_skips_active_booking(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.begin() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "UPDATE reservations SET status = 'ACTIVE' WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            self.assertFalse(mark_no_show(session, reservation_id, deadline))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(reservation.status, "ACTIVE")
        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

    def test_mark_no_show_skips_equipment_booking_without_deadline(self):
        self.lookup.return_value = self.service.BookingResource(
            id=1,
            status="ACTIVE",
            kind="EQUIPMENT",
        )
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.no_show import mark_no_show

        with Session(self.engine) as session:
            self.assertFalse(mark_no_show(
                session, reservation_id, END + timedelta(hours=1)
            ))

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertIsNone(deadline)
        self.assertEqual(reservation.status, "CONFIRMED")
        self.assertIsNone(reservation.no_show_at)
        self.assertIsNone(reservation.released_at)
        self.assertIsNone(allocation.released_at)

    def test_overdue_checkin_query_includes_deadline_boundary(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.overdue import find_overdue_checkins

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline - timedelta(microseconds=1)
                )],
                [],
            )
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [reservation_id],
            )
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline + timedelta(microseconds=1)
                )],
                [reservation_id],
            )

    def test_no_show_pass_is_idempotent_after_saved_deadline(self):
        booking = self._book()
        reservation_id = int(booking["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.worker import run_no_show_pass

        def session_factory():
            return Session(self.engine)
        self.assertEqual(run_no_show_pass(deadline, session_factory), 1)

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        original_reservation_timestamps = (
            reservation.no_show_at,
            reservation.released_at,
        )
        original_allocation_released_at = allocation.released_at
        self.assertEqual(original_reservation_timestamps, (deadline, deadline))
        self.assertEqual(original_allocation_released_at, deadline)

        self.assertEqual(
            run_no_show_pass(deadline + timedelta(minutes=1), session_factory),
            0,
        )

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT no_show_at, released_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT released_at FROM resource_allocations "
                "WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()

        self.assertEqual(
            (reservation.no_show_at, reservation.released_at),
            original_reservation_timestamps,
        )
        self.assertEqual(
            allocation.released_at, original_allocation_released_at,
        )

    def test_overdue_checkin_query_excludes_active_reservation(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.overdue import find_overdue_checkins

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [reservation_id],
            )

        with self.engine.begin() as connection:
            connection.execute(
                text("UPDATE reservations SET status = 'ACTIVE' WHERE id = :id"),
                {"id": reservation_id},
            )

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [],
            )

    def test_overdue_checkin_query_excludes_cancelled_reservation(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.overdue import find_overdue_checkins

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [reservation_id],
            )

        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE reservations "
                    "SET status = 'CANCELLED', cancelled_at = now(), released_at = now() "
                    "WHERE id = :id"
                ),
                {"id": reservation_id},
            )
            connection.execute(
                text(
                    "UPDATE resource_allocations "
                    "SET released_at = now() "
                    "WHERE reservation_id = :id"
                ),
                {"id": reservation_id},
            )

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [],
            )

    def test_overdue_checkin_query_excludes_no_show_reservation(self):
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        from app.modules.reservations.overdue import find_overdue_checkins

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [reservation_id],
            )

        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE reservations "
                    "SET status = 'NO_SHOW', no_show_at = :no_show_at, released_at = :released_at "
                    "WHERE id = :id"
                ),
                {
                    "id": reservation_id,
                    "no_show_at": deadline,
                    "released_at": deadline,
                },
            )
            connection.execute(
                text(
                    "UPDATE resource_allocations "
                    "SET released_at = :released_at "
                    "WHERE reservation_id = :id"
                ),
                {"id": reservation_id, "released_at": deadline},
            )

        with Session(self.engine) as session:
            self.assertEqual(
                [reservation.id for reservation in find_overdue_checkins(
                    session, deadline
                )],
                [],
            )

    def test_equipment_has_no_checkin_deadline(self):
        self.lookup.return_value = self.service.BookingResource(
            id=1,
            status="ACTIVE",
            kind="EQUIPMENT",
        )

        self._book()

        with self.engine.connect() as connection:
            self.assertTrue(connection.scalar(text(
                "SELECT booking_notification_pending FROM reservations"
            )))
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations"
            ))
        self.assertIsNone(deadline)
        self.assertEqual(self._counts(), (1, 1))

    def test_equipment_booking_is_excluded_from_overdue_checkins(self):
        self.lookup.return_value = self.service.BookingResource(
            id=1,
            status="ACTIVE",
            kind="EQUIPMENT",
        )
        result = self._book()
        reservation_id = int(result["id"])

        with self.engine.connect() as connection:
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations WHERE id = :id"
            ), {"id": reservation_id})
        self.assertIsNone(deadline)

        from app.modules.reservations.overdue import find_overdue_checkins

        with Session(self.engine) as session:
            overdue_ids = [
                reservation.id for reservation in find_overdue_checkins(
                    session, END + timedelta(days=1)
                )
            ]

        self.assertEqual(overdue_ids, [])

    def test_overlap_returns_conflict_without_extra_records(self):
        self._book()

        with self.assertRaises(HTTPException) as error:
            self._book(
                start=START + timedelta(minutes=30),
                end=END + timedelta(minutes=30),
            )

        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(
            error.exception.detail["code"],
            "RESERVATION_CONFLICT",
        )
        self.assertEqual(self._counts(), (1, 1))

    def test_adjacent_bookings_are_allowed(self):
        self._book()
        self._book(
            start=END,
            end=END + timedelta(hours=1),
        )

        self.assertEqual(self._counts(), (2, 2))

    def test_same_time_on_different_resources_is_allowed(self):
        self._book()

        self.lookup.return_value = self.service.BookingResource(
            id=2,
            status="ACTIVE",
            kind="ROOM",
        )
        self._book(resource_id=2)

        self.assertEqual(self._counts(), (2, 2))

    def test_invalid_times_create_no_records(self):
        cases = [
            (
                START.replace(tzinfo=None),
                END.replace(tzinfo=None),
                "INVALID_TIME_RANGE",
            ),
            (START, START, "INVALID_TIME_RANGE"),
            (
                NOW - timedelta(hours=1),
                NOW,
                "INVALID_TIME_RANGE",
            ),
            (
                START,
                START + timedelta(minutes=14),
                "DURATION_OUT_OF_RANGE",
            ),
            (
                START,
                START + timedelta(minutes=121),
                "DURATION_OUT_OF_RANGE",
            ),
            (
                NOW + timedelta(days=8),
                NOW + timedelta(days=8, hours=1),
                "OUTSIDE_BOOKING_WINDOW",
            ),
        ]

        for start, end, code in cases:
            with self.subTest(code=code, start=start):
                with self.assertRaises(HTTPException) as error:
                    self._book(start=start, end=end)

                self.assertEqual(
                    error.exception.status_code, 422
                )
                self.assertEqual(
                    error.exception.detail["code"], code
                )
                self.assertEqual(self._counts(), (0, 0))

    def test_missing_or_inactive_resources_create_no_records(self):
        cases = [
            (None, 404, "RESOURCE_NOT_FOUND"),
            (
                self.service.BookingResource(
                    id=1,
                    status="INACTIVE",
                    kind="ROOM",
                ),
                409,
                "RESOURCE_UNAVAILABLE",
            ),
        ]

        for resource, status_code, code in cases:
            with self.subTest(code=code):
                self.lookup.return_value = resource

                with self.assertRaises(HTTPException) as error:
                    self._book()

                self.assertEqual(
                    error.exception.status_code, status_code
                )
                self.assertEqual(
                    error.exception.detail["code"], code
                )
                self.assertEqual(self._counts(), (0, 0))

    def test_booking_retries_deadlock_with_a_fresh_transaction(self):
        from app.modules.reservations.schemas import ReservationCreateBody

        with Session(self.engine) as session:
            real_commit = session.commit
            attempts = 0

            def commit_after_one_deadlock():
                nonlocal attempts
                attempts += 1
                session.flush()
                if attempts == 1:
                    session.execute(text("""
                        DO $$ BEGIN
                            RAISE EXCEPTION 'simulated booking deadlock' USING ERRCODE = '40P01';
                        END $$;
                    """))
                real_commit()

            with patch.object(session, "commit", side_effect=commit_after_one_deadlock):
                result = self.service.create_reservation(
                    session, 7,
                    ReservationCreateBody(resourceId=1, startTime=START, endTime=END),
                    get_resource=self.lookup, settings=self.settings,
                )

        self.assertEqual(attempts, 2)
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(self._counts(), (1, 1))
        self.lookup.assert_called_once_with(1)

    def test_booking_deadlock_retry_is_bounded_and_other_failures_are_not_retried(self):
        from app.modules.reservations.schemas import ReservationCreateBody

        for sqlstate, expected_attempts in (("40P01", 2), ("08006", 1)):
            with self.subTest(sqlstate=sqlstate), Session(self.engine) as session:
                attempts = 0

                def failing_commit():
                    nonlocal attempts
                    attempts += 1
                    session.flush()
                    session.execute(text(f"""
                        DO $$ BEGIN
                            RAISE EXCEPTION 'simulated storage failure' USING ERRCODE = '{sqlstate}';
                        END $$;
                    """))

                with patch.object(session, "commit", side_effect=failing_commit):
                    with self.assertRaises(OperationalError) as caught:
                        self.service.create_reservation(
                            session, 7,
                            ReservationCreateBody(resourceId=1, startTime=START, endTime=END),
                            get_resource=self.lookup, settings=self.settings,
                        )
                self.assertEqual(caught.exception.orig.sqlstate, sqlstate)
                self.assertEqual(attempts, expected_attempts)
                self.assertFalse(session.in_transaction())
                self.assertEqual(self._counts(), (0, 0))

    def test_simultaneous_overlaps_have_one_winner(self):
        barrier = Barrier(2)
        request_state = local()
        original_check = self.service._blocking_booking

        def synchronized_check(*args):
            result = original_check(*args)

            # Both requests complete the initial overlap check
            # before either starts saving.
            if result is None and not getattr(request_state, "synchronized", False):
                request_state.synchronized = True
                barrier.wait(timeout=10)

            return result

        def attempt():
            try:
                self._book()
                return "booked"
            except HTTPException as error:
                if (
                    error.status_code == 409
                    and error.detail["code"]
                    == "RESERVATION_CONFLICT"
                ):
                    return "conflict"
                raise

        with patch.object(
            self.service,
            "_blocking_booking",
            side_effect=synchronized_check,
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [
                    executor.submit(attempt)
                    for _ in range(2)
                ]
                results = [
                    future.result(timeout=30)
                    for future in futures
                ]

        self.assertEqual(
            sorted(results), ["booked", "conflict"]
        )
        self.assertEqual(self._counts(), (1, 1))


if __name__ == "__main__":
    unittest.main()
