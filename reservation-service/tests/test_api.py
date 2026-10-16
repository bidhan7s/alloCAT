"""Booking HTTP contract tests without a database or live backend."""

import os
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient


class BookingApiTests(unittest.TestCase):
    def setUp(self):
        # Import the application with a dummy database address.
        # Creating the engine does not connect to PostgreSQL.
        with patch.dict(os.environ, {
            "DATABASE_URL": (
                "postgresql+psycopg://unused:unused@localhost/unused"
            ),
        }):
            from app.core.db import get_db
            from app.main import app
            from app.modules.reservations.dependencies import (
                BookingContext,
                get_booking_context,
            )

        self.app = app
        self.context_dependency = get_booking_context
        self.db = object()
        self.lookup = Mock()

        context = BookingContext(
            user_id=7,
            get_resource=self.lookup,
        )

        # Replace dependencies only for these tests.
        previous_overrides = app.dependency_overrides.copy()
        self.addCleanup(
            setattr, app, "dependency_overrides", previous_overrides
        )
        app.dependency_overrides = {
            get_db: lambda: self.db,
            get_booking_context: lambda: context,
        }

        self.client = self.enterContext(TestClient(app))
        self.create_booking = self.enterContext(
            patch(
                "app.modules.reservations.router.create_reservation"
            )
        )

        self.body = {
            "resourceId": 12,
            "startTime": "2030-01-06T10:00:00+00:00",
            "endTime": "2030-01-06T11:00:00+00:00",
        }

    def test_success_returns_201_and_uses_context_owner(self):
        expected = {
            "id": "42",
            "userId": "7",
            "resourceId": "12",
            "startTime": "2030-01-06T10:00:00Z",
            "endTime": "2030-01-06T11:00:00Z",
            "status": "CONFIRMED",
            "createdAt": "2030-01-01T09:00:00Z",
        }
        # The response model normalizes service timestamps to UTC's Z form.
        self.create_booking.return_value = {
            **expected,
            "startTime": self.body["startTime"],
            "endTime": self.body["endTime"],
            "createdAt": "2030-01-01T09:00:00+00:00",
        }

        response = self.client.post(
            "/api/v1/reservations", json=self.body
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), expected)
        self.assertEqual(
            response.headers["cache-control"], "no-store"
        )
        self.create_booking.assert_called_once()

        args, kwargs = self.create_booking.call_args
        self.assertIs(args[0], self.db)
        self.assertEqual(args[1], 7)
        self.assertEqual(args[2].resource_id, 12)
        self.assertIs(kwargs["get_resource"], self.lookup)

    def test_client_cannot_choose_the_booking_owner(self):
        response = self.client.post(
            "/api/v1/reservations",
            json={**self.body, "userId": 999},
        )

        self.assertEqual(response.status_code, 422)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "VALIDATION_ERROR")
        self.assertTrue(any(
            error["field"] == "userId"
            for error in detail["fieldErrors"]
        ))
        self.create_booking.assert_not_called()

    def test_unconnected_integration_returns_503(self):
        # Restore the real placeholder dependency for this test.
        self.app.dependency_overrides.pop(
            self.context_dependency
        )

        response = self.client.post(
            "/api/v1/reservations", json=self.body
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"]["code"],
            "BOOKING_DEPENDENCIES_UNAVAILABLE",
        )
        self.create_booking.assert_not_called()

    def test_booking_conflict_preserves_error_response(self):
        from app.modules.reservations.errors import (
            reservation_error,
        )

        self.create_booking.side_effect = reservation_error(
            409,
            "RESERVATION_CONFLICT",
            "That time slot is already booked.",
        )

        response = self.client.post(
            "/api/v1/reservations", json=self.body
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"],
            {
                "code": "RESERVATION_CONFLICT",
                "message": "That time slot is already booked.",
                "fieldErrors": [],
            },
        )

    def test_unexpected_failure_returns_generic_500(self):
        self.create_booking.side_effect = RuntimeError(
            "Internal database details"
        )

        response = self.client.post(
            "/api/v1/reservations", json=self.body
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()["detail"]["code"],
            "INTERNAL_ERROR",
        )
        self.assertNotIn(
            "Internal database details", response.text
        )


if __name__ == "__main__":
    unittest.main()
