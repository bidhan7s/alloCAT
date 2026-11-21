"""SCRUM-97: personal booking rules and ownership through the Nginx gateway.

Fixture setup may use Backend directly. Every request under verification uses
the frontend origin; PostgreSQL checks independently confirm the storage owner.
"""

import os
import time
import unittest
from datetime import datetime, timedelta

import httpx
from sqlalchemy import text

from test_backend_integration import LiveServiceTestCase


class LivePersonalBookingGatewayTests(LiveServiceTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        origin = os.getenv("LIVE_FRONTEND_API_URL")
        if not origin:
            raise unittest.SkipTest("Requires the isolated frontend gateway")
        cls.gateway = httpx.Client(base_url=origin, timeout=10)
        cls.addClassCleanup(cls.gateway.close)

    def login_through_gateway(self, account):
        credentials = self.accounts[account]
        response = self.gateway.post("/api/v1/auth/login", json={
            "email": credentials["email"], "password": credentials["password"],
        })
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['accessToken']}"}

    def test_booking_notification_and_read_retries_do_not_duplicate_for_both_roles(self):
        for account in ("student", "admin"):
            with self.subTest(account=account):
                self._create_fixture_accounts()
                owner = self.login_through_gateway(account)
                outsider = self.login_through_gateway("admin" if account == "student" else "other")
                resource = self.create_resource("EQUIPMENT")
                body = self.booking_body(resource)
                booked = self.gateway.post("/api/v1/reservations", headers=owner, json=body)
                self.assertEqual(booked.status_code, 201, booked.text)
                booking_id = booked.json()["id"]

                # Direct booking has no success-replay contract: retrying this
                # exact interval must conflict, without creating another row.
                retried = self.gateway.post("/api/v1/reservations", headers=owner, json=body)
                self.assertEqual(retried.status_code, 409, retried.text)
                self.assertEqual(retried.json()["detail"]["code"], "RESERVATION_CONFLICT")

                # Wait for the actual scheduled worker, not a test-created notice.
                deadline = time.monotonic() + 90
                while True:
                    notices = self.gateway.get("/api/v1/notifications", headers=owner)
                    self.assertEqual(notices.status_code, 200, notices.text)
                    self.assertEqual(notices.headers["Cache-Control"], "no-store")
                    matching = [item for item in notices.json()["items"]
                                if item["eventType"] == "BOOKING_CONFIRMED"
                                and item["eventId"] == booking_id]
                    if matching:
                        break
                    if time.monotonic() >= deadline:
                        self.fail(f"Worker did not notify booking {booking_id}: {notices.text}")
                    time.sleep(0.5)
                self.assertEqual(len(matching), 1)
                notice = matching[0]
                self.assertEqual(notice["payload"]["reservationId"], booking_id)
                self.assertEqual(notice["payload"]["resourceId"], resource["id"])
                for field in ("startTime", "endTime"):
                    self.assertEqual(datetime.fromisoformat(notice["payload"][field]),
                                     datetime.fromisoformat(body[field]))
                self.assertIsNone(notice["readAt"])
                self.assertTrue(notices.json()["hasUnread"])
                path = f"/api/v1/notifications/{notice['id']}/read"

                # Supplying another owner or notice ID must not bypass identity.
                hidden = self.gateway.get("/api/v1/notifications", headers=outsider,
                                          params={"userId": self.accounts[account]["id"]})
                self.assertEqual(hidden.status_code, 200, hidden.text)
                self.assertEqual(hidden.json()["items"], [])
                denied = self.gateway.patch(path, headers=outsider)
                self.assertEqual(denied.status_code, 404, denied.text)
                self.assertEqual(denied.json()["detail"]["code"], "NOTIFICATION_NOT_FOUND")
                still_unread = self.gateway.get("/api/v1/notifications", headers=owner)
                self.assertEqual(still_unread.status_code, 200, still_unread.text)
                self.assertIsNone(still_unread.json()["items"][0]["readAt"])

                first_read = self.gateway.patch(path, headers=owner)
                self.assertEqual(first_read.status_code, 200, first_read.text)
                self.assertIsNotNone(first_read.json()["readAt"])
                for _ in range(2):
                    replay = self.gateway.patch(path, headers=owner)
                    self.assertEqual(replay.status_code, 200, replay.text)
                    self.assertEqual(replay.json(), first_read.json())
                    refreshed = self.gateway.get("/api/v1/notifications", headers=owner)
                    self.assertEqual(refreshed.status_code, 200, refreshed.text)
                    self.assertEqual(refreshed.json()["items"], [first_read.json()])
                    self.assertFalse(refreshed.json()["hasUnread"])

                history = self.gateway.get("/api/v1/reservations", headers=owner)
                self.assertEqual(history.status_code, 200, history.text)
                self.assertEqual([item["id"] for item in history.json()["items"]], [booking_id])
                with self.reservation_db.connect() as db:
                    self.assertEqual(db.scalar(text(
                        "SELECT count(*) FROM notifications WHERE user_id = :owner "
                        "AND event_type = 'BOOKING_CONFIRMED' AND event_id = :booking"
                    ), {"owner": int(self.accounts[account]["id"]), "booking": int(booking_id)}), 1)
                    self.assertEqual(db.scalar(text(
                        "SELECT count(*) FROM resource_allocations WHERE reservation_id = :booking"
                    ), {"booking": int(booking_id)}), 1)

    def test_configured_limits_are_read_and_enforced_through_gateway(self):
        headers = self.login_through_gateway("student")
        response = self.gateway.get("/api/v1/reservations/booking-rules", headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        rules = response.json()
        maximum = int(os.getenv("LIVE_EXPECTED_MAX_DURATION_MINUTES", "120"))
        advance = int(os.getenv("LIVE_EXPECTED_ADVANCE_DAYS", "7"))
        self.assertEqual(rules["maximumDurationMinutes"], maximum)
        self.assertEqual(rules["advanceDays"], advance)
        self.assertEqual(rules["minimumDurationMinutes"], 15)

        resource = self.create_resource("EQUIPMENT")
        body = self.booking_body(resource)
        start = datetime.fromisoformat(body["startTime"])
        for changes, code in (
            ({"endTime": (start + timedelta(minutes=maximum + 1)).isoformat()},
             "DURATION_OUT_OF_RANGE"),
            ({"startTime": (start + timedelta(days=advance)).isoformat(),
              "endTime": (start + timedelta(days=advance, minutes=15)).isoformat()},
             "OUTSIDE_BOOKING_WINDOW"),
        ):
            with self.subTest(code=code):
                rejected = self.gateway.post(
                    "/api/v1/reservations", headers=headers, json={**body, **changes},
                )
                self.assertEqual(rejected.status_code, 422, rejected.text)
                self.assertEqual(rejected.json()["detail"]["code"], code)
                self.assertEqual(rejected.json()["detail"]["fieldErrors"], [])
                self.assertEqual(rejected.headers["Cache-Control"], "no-store")

        # Rejections must not leave partial bookings or allocations in either store.
        for engine in (self.reservation_db, self.backend_db):
            with engine.connect() as connection:
                for table in ("reservations", "resource_allocations"):
                    self.assertEqual(connection.scalar(text(
                        f"SELECT count(*) FROM {table} WHERE resource_id = :id"
                    ), {"id": int(resource["id"])}), 0)

        accepted = self.gateway.post("/api/v1/reservations", headers=headers, json={
            **body, "endTime": (start + timedelta(minutes=maximum)).isoformat(),
        })
        self.assertEqual(accepted.status_code, 201, accepted.text)

    def test_both_roles_view_and_cancel_only_their_own_bookings_through_gateway(self):
        for account in ("student", "admin"):
            with self.subTest(account=account):
                self._create_fixture_accounts()
                owner = self.login_through_gateway(account)
                # An administrator must not gain access to a student's booking.
                outsider = self.login_through_gateway("admin" if account == "student" else "other")
                resource = self.create_resource("EQUIPMENT")
                booked = self.gateway.post(
                    "/api/v1/reservations", headers=owner, json=self.booking_body(resource),
                )
                self.assertEqual(booked.status_code, 201, booked.text)
                booking = booked.json()
                self.assertEqual(booking["userId"], self.accounts[account]["id"])
                path = f"/api/v1/reservations/{booking['id']}/cancel"

                # Supplying another owner's ID cannot change personal history scope.
                hidden = self.gateway.get("/api/v1/reservations", headers=outsider,
                                          params={"userId": booking["userId"]})
                self.assertEqual(hidden.status_code, 200, hidden.text)
                self.assertEqual(hidden.json()["items"], [])
                denied = self.gateway.post(path, headers=outsider)
                self.assertEqual(denied.status_code, 404, denied.text)
                self.assertEqual(denied.json()["detail"]["code"], "RESERVATION_NOT_FOUND")

                for headers in (None, {"Authorization": "Bearer invalid-token"}):
                    unauthorized = self.gateway.post(path, headers=headers)
                    self.assertEqual(unauthorized.status_code, 401, unauthorized.text)
                    self.assertEqual(unauthorized.headers["WWW-Authenticate"], "Bearer")

                history = self.gateway.get("/api/v1/reservations", headers=owner)
                self.assertEqual(history.status_code, 200, history.text)
                self.assertEqual([item["id"] for item in history.json()["items"]], [booking["id"]])
                self.assertEqual(history.json()["items"][0]["status"], "CONFIRMED")
                cancelled = self.gateway.post(path, headers=owner)
                self.assertEqual(cancelled.status_code, 200, cancelled.text)
                self.assertEqual(cancelled.json()["status"], "CANCELLED")
                refreshed = self.gateway.get("/api/v1/reservations", headers=owner)
                self.assertEqual(refreshed.status_code, 200, refreshed.text)
                self.assertEqual(refreshed.json()["items"][0]["status"], "CANCELLED")

                with self.reservation_db.connect() as connection:
                    row = connection.execute(text(
                        "SELECT r.status, r.cancelled_at, a.released_at "
                        "FROM reservations r JOIN resource_allocations a ON a.reservation_id = r.id "
                        "WHERE r.id = :id"
                    ), {"id": int(booking["id"])}).one()
                    self.assertEqual(row.status, "CANCELLED")
                    self.assertIsNotNone(row.cancelled_at)
                    self.assertEqual(row.cancelled_at, row.released_at)
                with self.backend_db.connect() as connection:
                    self.assertEqual(connection.scalar(text(
                        "SELECT count(*) FROM reservations WHERE resource_id = :id"
                    ), {"id": int(resource["id"])}), 0)
