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

    def test_real_booking_dependency_requires_authentication(self):
        # Restore the real dependency; anonymous requests must not reach booking.
        self.app.dependency_overrides.pop(
            self.context_dependency
        )

        response = self.client.post(
            "/api/v1/reservations", json=self.body
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["detail"]["code"],
            "AUTHENTICATION_REQUIRED",
        )
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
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


class PersonalReservationsApiTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.core.db import get_db
            from app.main import app
            from app.modules.reservations.dependencies import (
                PersonalReservationsContext, get_personal_reservations_context,
            )

        self.app = app
        self.context_dependency = get_personal_reservations_context
        self.lookup = Mock()
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        app.dependency_overrides = {
            get_db: lambda: object(),
            get_personal_reservations_context: lambda: PersonalReservationsContext(
                user_id=7, get_resource=self.lookup
            ),
        }
        self.client = self.enterContext(TestClient(app))
        self.assemble = self.enterContext(patch(
            "app.modules.reservations.router.get_personal_reservations"
        ))

    def test_default_placeholder_returns_503_without_running_service(self):
        self.app.dependency_overrides.pop(self.context_dependency)

        for headers in ({}, {"Authorization": "Bearer example-token"}):
            with self.subTest(headers=headers):
                response = self.client.get("/api/v1/reservations", headers=headers)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": {
                    "code": "PERSONAL_RESERVATIONS_DEPENDENCIES_UNAVAILABLE",
                    "message": "Personal reservations are temporarily unavailable. Please try again later.",
                    "fieldErrors": [],
                }})
        self.assemble.assert_not_called()

    def test_empty_list_is_successful(self):
        from app.modules.reservations.schemas import PersonalReservationsResponse

        self.assemble.return_value = PersonalReservationsResponse(items=[])
        response = self.client.get("/api/v1/reservations")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"items": []})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.assemble.call_args.args[1], 7)
        self.assertIs(self.assemble.call_args.kwargs["get_resource"], self.lookup)

    def test_resource_outage_remains_503_instead_of_authentication_error(self):
        from app.modules.reservations.errors import reservation_error

        self.assemble.side_effect = reservation_error(
            503, "RESOURCE_SERVICE_UNAVAILABLE", "Please try again."
        )
        response = self.client.get("/api/v1/reservations")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["code"], "RESOURCE_SERVICE_UNAVAILABLE")

    def test_unexpected_failure_hides_internal_details(self):
        self.assemble.side_effect = RuntimeError("private database details")
        response = self.client.get("/api/v1/reservations")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"]["code"], "INTERNAL_ERROR")
        self.assertNotIn("private database details", response.text)


if __name__ == "__main__":
    unittest.main()
