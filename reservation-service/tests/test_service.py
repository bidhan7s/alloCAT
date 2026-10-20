"""Booking logic checks against PostgreSQL."""

import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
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
                "TRUNCATE check_ins, resource_allocations, reservations "
                "RESTART IDENTITY"
            ))

        with patch.dict(os.environ, {
            "DATABASE_URL": self.database_url,
        }):
            from app.core.config import Settings
            from app.modules.reservations import service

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
                return httpx.Response(200, json={"id": "17", "role": role})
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
                self.assertEqual(response.json()["userId"], "17")
                self.assertEqual(
                    [request.url.path for request in requests],
                    ["/api/v1/users/me", "/api/v1/resources/1"],
                )
                with Session(self.engine) as session:
                    reservation = session.get(
                        self.service.Reservation, int(response.json()["id"]),
                    )
                    self.assertEqual(reservation.user_id, 17)
                    self.assertEqual(reservation.allocation.resource_id, 1)
                    self.assertEqual(reservation.allocation.start_time, start)
                    self.assertEqual(reservation.allocation.end_time, end)
                    expected_deadline = (
                        start + timedelta(minutes=15) if kind == "ROOM" else None
                    )
                    self.assertEqual(reservation.checkin_deadline, expected_deadline)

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
                },
                {
                    "id": own["id"], "resourceId": "1",
                    "resource": self._resource_summary().model_dump(),
                    "startTime": "2030-01-06T14:00:00Z",
                    "endTime": "2030-01-06T15:00:00Z", "status": "CONFIRMED",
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
            deadline = connection.scalar(text(
                "SELECT checkin_deadline FROM reservations"
            ))
        self.assertEqual(
            deadline, START + timedelta(minutes=15)
        )
        self.lookup.assert_called_once_with(1)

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

    def test_simultaneous_overlaps_have_one_winner(self):
        barrier = Barrier(2)
        original_check = self.service._blocking_booking

        def synchronized_check(*args):
            result = original_check(*args)

            # Both requests complete the initial overlap check
            # before either starts saving.
            if result is None:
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
