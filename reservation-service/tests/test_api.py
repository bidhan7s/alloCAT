"""Booking HTTP contract tests without a database or live backend."""

import os
import unittest
from unittest.mock import Mock, patch

import httpx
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

    def test_real_history_dependency_requires_authentication(self):
        self.app.dependency_overrides.pop(self.context_dependency)

        for headers in ({}, {"Authorization": "Basic example-token"}):
            with self.subTest(headers=headers):
                response = self.client.get("/api/v1/reservations", headers=headers)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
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


class CancellationApiTests(unittest.TestCase):
    def setUp(self):
        from app.auth import get_backend_client
        from app.core.config import Settings, get_settings

        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.core.db import get_db
            from app.main import app

        self.requests = []
        self.account_response = httpx.Response(200, json={"id": "17", "role": "student"})
        self.account_error = None

        def handler(request):
            self.requests.append(request)
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            if self.account_error is not None:
                raise self.account_error("Account lookup failed", request=request)
            return self.account_response

        backend_client = self.enterContext(httpx.Client(transport=httpx.MockTransport(handler)))
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )
        self.db = object()
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        # Keep real authentication and cancellation context; replace only boundaries.
        app.dependency_overrides = {
            get_db: lambda: self.db,
            get_settings: lambda: settings,
            get_backend_client: lambda: backend_client,
        }
        self.client = self.enterContext(TestClient(app))
        self.cancel = self.enterContext(patch("app.modules.reservations.router.cancel_reservation"))
        self.result = {
            "id": "42", "status": "CANCELLED",
            "cancelledAt": "2030-01-05T14:00:00+00:00",
            "releasedAt": "2030-01-05T14:00:00+00:00",
        }
        self.cancel.return_value = self.result.copy()
        self.headers = {"Authorization": "Bearer existing-token"}

    def post(self, reservation_id="42", **kwargs):
        return self.client.post(
            f"/api/v1/reservations/{reservation_id}/cancel",
            headers=self.headers, **kwargs,
        )

    def test_success_uses_verified_identity_and_serializes_response(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {
            "id": "42", "status": "CANCELLED",
            "cancelledAt": "2030-01-05T14:00:00Z",
            "releasedAt": "2030-01-05T14:00:00Z",
        })
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.cancel.assert_called_once_with(self.db, 17, 42)
        self.assertEqual(len(self.requests), 1)

    def test_client_supplied_identity_and_time_cannot_override_server_values(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.account_response = httpx.Response(200, json={"id": "17", "role": role})
                self.cancel.reset_mock()
                response = self.post(json={"userId": 999, "cancelledAt": "1900-01-01T00:00:00Z"})
                self.assertEqual(response.status_code, 200)
                self.cancel.assert_called_once_with(self.db, 17, 42)
                self.assertEqual(response.json()["cancelledAt"], "2030-01-05T14:00:00Z")

    def test_missing_or_malformed_credentials_never_reach_service(self):
        for headers in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer"}):
            with self.subTest(headers=headers):
                response = self.client.post("/api/v1/reservations/42/cancel", headers=headers)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(self.requests, [])
        self.cancel.assert_not_called()

    def test_rejected_or_inactive_account_never_reaches_service(self):
        self.account_response = httpx.Response(401)
        response = self.post()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"]["code"], "INVALID_OR_INACTIVE_ACCOUNT")
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.cancel.assert_not_called()

    def test_both_roles_cancel_using_the_current_verified_account(self):
        self.assertEqual(self.post().status_code, 200)
        self.cancel.assert_called_once_with(self.db, 17, 42)
        self.cancel.reset_mock()
        self.account_response = httpx.Response(200, json={"id": "29", "role": "administrator"})
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "CANCELLED")
        self.cancel.assert_called_once_with(self.db, 29, 42)
        self.assertEqual(len(self.requests), 2)

    def test_inactive_administrator_cannot_cancel_after_successful_request(self):
        self.account_response = httpx.Response(200, json={"id": "17", "role": "administrator"})
        self.assertEqual(self.post().status_code, 200)
        self.cancel.reset_mock()
        self.account_response = httpx.Response(401)

        self.assertEqual(self.post().status_code, 401)
        self.cancel.assert_not_called()
        self.assertEqual(len(self.requests), 2)

    def test_account_outage_and_invalid_response_remain_retryable(self):
        for upstream in (httpx.Response(500), httpx.Response(200, json={"id": "17"})):
            with self.subTest(status=upstream.status_code):
                self.account_response = upstream
                response = self.post()
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["detail"]["code"], "ACCOUNT_CHECK_UNAVAILABLE")
                self.assertTrue(response.json()["detail"]["retryable"])
                self.assertEqual(response.headers["Retry-After"], "5")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.cancel.assert_not_called()

    def test_account_timeout_never_reaches_service(self):
        self.account_error = httpx.ReadTimeout
        response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()["detail"]["retryable"])
        self.cancel.assert_not_called()

    def test_invalid_reservation_ids_are_validation_errors(self):
        for reservation_id in ("abc", "0", "-1", "1.5", "9223372036854775808"):
            with self.subTest(reservation_id=reservation_id):
                response = self.post(reservation_id)
                self.assertEqual(response.status_code, 422)
                detail = response.json()["detail"]
                self.assertEqual(detail["code"], "VALIDATION_ERROR")
                self.assertTrue(any(
                    item["field"] == "reservation_id"
                    for item in detail["fieldErrors"]
                ))
                self.assertEqual(response.headers["cache-control"], "no-store")
        self.cancel.assert_not_called()

    def test_service_errors_keep_status_and_structured_details(self):
        from app.modules.reservations.errors import reservation_error

        for role in ("student", "administrator"):
            self.account_response = httpx.Response(200, json={"id": "17", "role": role})
            for status, code in ((404, "RESERVATION_NOT_FOUND"),
                                 (409, "RESERVATION_NOT_CANCELLABLE"),
                                 (409, "RESERVATION_ALREADY_STARTED")):
                with self.subTest(role=role, code=code):
                    self.cancel.reset_mock()
                    self.cancel.side_effect = reservation_error(status, code, "Cancellation rejected.")
                    response = self.post()
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(response.json(), {"detail": {
                        "code": code, "message": "Cancellation rejected.", "fieldErrors": [],
                    }})
                    self.cancel.assert_called_once_with(self.db, 17, 42)

    def test_unexpected_failure_hides_internal_details(self):
        self.cancel.side_effect = RuntimeError("private database information")
        response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"]["code"], "INTERNAL_ERROR")
        self.assertNotIn("private database information", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_response_schema_rejects_invalid_service_results(self):
        for update in ({"status": "CONFIRMED"}, {"cancelledAt": None},
                       {"releasedAt": "2030-01-05T14:00:00"}):
            with self.subTest(update=update):
                self.cancel.return_value = {**self.result, **update}
                response = self.post()
                self.assertEqual(response.status_code, 500)
                self.assertEqual(response.json()["detail"]["code"], "INTERNAL_ERROR")

    def test_application_errors_are_not_stored_by_http_caches(self):
        from app.modules.reservations.errors import reservation_error

        self.cancel.side_effect = reservation_error(404, "RESERVATION_NOT_FOUND", "Not found.")
        response = self.post()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers.get("cache-control"), "no-store")


if __name__ == "__main__":
    unittest.main()
