"""Real login, booking, and catalog reads through the frontend Vite proxy."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import httpx
from sqlalchemy import text

import test_backend_integration as backend_integration


class LiveFrontendRoutingTests(backend_integration.LiveServiceTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        url = os.getenv("LIVE_FRONTEND_API_URL")
        if not url:
            raise unittest.SkipTest("Requires the isolated frontend proxy")
        cls.frontend = httpx.Client(base_url=url, timeout=10)
        cls.addClassCleanup(cls.frontend.close)

    def test_simultaneous_proxy_bookings_have_one_winner_and_allow_adjacent_slots(self):
        # HTTP requests start together without patching either running service.
        # The service suite separately forces the database-constraint race.
        for kind in ("ROOM", "EQUIPMENT"):
            with self.subTest(kind=kind):
                # Each kind is a separate booking-race scenario; the previous
                # winner and adjacent booking must not consume its account cap.
                self._clear_booking_fixtures()
                resource = self.create_resource(kind)
                body = self.booking_body(resource)
                barrier = Barrier(2)

                def attempt(account):
                    barrier.wait(timeout=10)
                    return self.book(body, account, client=self.frontend)

                with ThreadPoolExecutor(max_workers=2) as executor:
                    futures = [executor.submit(attempt, name) for name in ("student", "other")]
                    responses = [future.result(timeout=30) for future in futures]
                self.assertEqual(
                    sorted(response.status_code for response in responses), [201, 409],
                    [response.text for response in responses],
                )
                conflict = next(response for response in responses if response.status_code == 409)
                self.assertEqual(conflict.json()["detail"]["code"], "RESERVATION_CONFLICT")
                for engine, expected in ((self.reservation_db, 1), (self.backend_db, 0)):
                    with engine.connect() as connection:
                        for table in ("reservations", "resource_allocations"):
                            count = connection.scalar(text(
                                f"SELECT count(*) FROM {table} WHERE resource_id = :id"
                            ), {"id": int(resource["id"])})
                            self.assertEqual(count, expected, table)

                adjacent_body = {
                    **body, "startTime": body["endTime"],
                    "endTime": (
                        datetime.fromisoformat(body["endTime"]) + timedelta(hours=1)
                    ).isoformat(),
                }
                adjacent = self.book(adjacent_body, "other", client=self.frontend)
                self.assertEqual(adjacent.status_code, 201, adjacent.text)

    def test_direct_backend_booking_stays_closed_even_when_reservation_is_unreachable(self):
        unreachable_url = os.getenv("LIVE_CATALOG_UNAVAILABLE_API_URL")
        if not unreachable_url:
            self.skipTest("Requires the backend with an unreachable Reservation API")
        resource = self.create_resource()
        body = self.booking_body(resource)
        with httpx.Client(base_url=unreachable_url, timeout=5) as unreachable:
            for client in (self.backend, unreachable):
                for account in ("student", "admin"):
                    with self.subTest(backend=str(client.base_url), account=account):
                        response = self.book(body, account, client=client)
                        self.assertEqual(response.status_code, 409, response.text)
                        self.assertEqual(
                            response.json()["detail"]["code"], "RESERVATION_SERVICE_REQUIRED",
                        )
                anonymous = client.post("/api/v1/reservations", json=body)
                self.assertEqual(anonymous.status_code, 401, anonymous.text)

        for engine in (self.backend_db, self.reservation_db):
            with engine.connect() as connection:
                for table in ("reservations", "resource_allocations"):
                    self.assertEqual(connection.scalar(text(
                        f"SELECT count(*) FROM {table} WHERE resource_id = :id"
                    ), {"id": int(resource["id"])}), 0)
        # Closing the old counter must leave the routed booking path usable.
        booked = self.book(body, client=self.frontend)
        self.assertEqual(booked.status_code, 201, booked.text)

    def test_login_booking_history_catalog_and_cancellation_through_proxy(self):
        login = self.frontend.post("/api/v1/auth/login", json={
            "email": "demo.student01@example.com",
            "password": "Allocat demo password 2026!",
        })
        self.assertEqual(login.status_code, 200, login.text)
        headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
        identity = self.frontend.get("/api/v1/users/me", headers=headers)
        self.assertEqual(identity.status_code, 200, identity.text)

        category = f"scrum73-routing-{uuid4().hex[:12]}"
        resource = self.create_resource(category=category)
        start = (datetime.now(UTC) + timedelta(days=1)).replace(
            hour=14, minute=0, second=0, microsecond=0,
        )
        body = {
            "resourceId": int(resource["id"]),
            "startTime": start.isoformat(),
            "endTime": (start + timedelta(hours=1)).isoformat(),
        }
        booked = self.frontend.post("/api/v1/reservations", headers=headers, json=body)
        self.assertEqual(booked.status_code, 201, booked.text)
        reservation_id = int(booked.json()["id"])
        self.assertEqual(booked.json()["userId"], identity.json()["id"])

        history = self.frontend.get("/api/v1/reservations", headers=headers)
        self.assertEqual(history.status_code, 200, history.text)
        self.assertIn(str(reservation_id), [item["id"] for item in history.json()["items"]])

        with self.reservation_db.connect() as connection:
            self.assertEqual(connection.scalar(text(
                "SELECT resource_id FROM reservations WHERE id = :id"
            ), {"id": reservation_id}), int(resource["id"]))
        with self.backend_db.connect() as connection:
            self.assertEqual(connection.scalar(text(
                "SELECT count(*) FROM reservations WHERE resource_id = :id"
            ), {"id": int(resource["id"])}), 0)

        def assert_catalog_availability(expected):
            for path in ("/api/v1/resources", "/api/v1/resources/availability"):
                with self.subTest(path=path, available=expected):
                    result = self.frontend.get(path, headers=headers, params={
                        "category": category,
                        "startTime": body["startTime"], "endTime": body["endTime"],
                        "availableOnly": "false",
                    })
                    self.assertEqual(result.status_code, 200, result.text)
                    matches = [item for item in result.json()["items"] if item["id"] == resource["id"]]
                    self.assertEqual(len(matches), 1, result.text)
                    self.assertIs(matches[0]["isAvailable"], expected)

        assert_catalog_availability(False)
        cancelled = self.frontend.post(
            f"/api/v1/reservations/{reservation_id}/cancel", headers=headers,
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "CANCELLED")
        assert_catalog_availability(True)
