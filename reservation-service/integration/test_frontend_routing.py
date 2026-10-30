"""Real login, booking, and catalog reads through the frontend Vite proxy."""

import os
import unittest
from datetime import UTC, datetime, timedelta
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
