"""Check-in HTTP contract with real dependencies and simulated backend/service."""

import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient


class CheckInApiTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.auth import get_backend_client
            from app.core.config import Settings, get_settings
            from app.core.db import get_db
            from app.main import app

        self.account = {"id": "17", "role": "student"}
        self.backend_status = 200
        self.backend_failure = None
        self.backend_requests = []

        def handler(request):
            self.backend_requests.append(request)
            self.assertEqual(
                str(request.url), "http://backend:8000/api/v1/users/me",
            )
            self.assertEqual(
                request.headers["Authorization"], "Bearer existing-token",
            )
            if self.backend_failure is not None:
                raise self.backend_failure("Backend unavailable", request=request)
            return httpx.Response(self.backend_status, json=self.account)

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )
        self.db = object()
        previous_overrides = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous_overrides)
        app.dependency_overrides = {
            get_db: lambda: self.db,
            get_backend_client: lambda: backend_client,
            get_settings: lambda: settings,
        }
        self.client = self.enterContext(TestClient(app))
        self.service = self.enterContext(patch(
            "app.modules.reservations.router.check_in_reservation"
        ))
        self.resource_lookup = self.enterContext(patch(
            "app.modules.reservations.dependencies.fetch_booking_resource"
        ))
        self.url = "/api/v1/reservations/42/check-in"
        self.headers = {"Authorization": "Bearer existing-token"}
        self.body = {"qrPayload": "room:123"}
        self.success = {
            "id": "42", "status": "ACTIVE",
            "checkedInAt": "2030-01-06T14:01:00.123456Z",
        }
        self.service.return_value = dict(self.success)

    def assert_status(self, response, status):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_first_success_uses_verified_owner_and_lazy_callback(self):
        response = self.client.post(self.url, json=self.body, headers=self.headers)

        self.assert_status(response, 200)
        self.assertEqual(response.json(), self.success)
        self.service.assert_called_once()
        args, kwargs = self.service.call_args
        self.assertEqual(args, (self.db, 17, 42, "room:123"))
        self.assertTrue(callable(kwargs["get_resource"]))
        self.assertEqual(len(self.backend_requests), 1)
        self.resource_lookup.assert_not_called()

    def test_both_roles_use_the_current_backend_account_id(self):
        for role, account_id in (("student", "17"), ("administrator", "83")):
            with self.subTest(role=role):
                self.account = {"id": account_id, "role": role}
                self.service.reset_mock()

                response = self.client.post(self.url, json=self.body, headers=self.headers)

                self.assert_status(response, 200)
                self.assertEqual(self.service.call_args.args[1], int(account_id))
                self.resource_lookup.assert_not_called()

    def test_repeat_serializes_original_timestamp_and_current_status(self):
        for status in ("ACTIVE", "COMPLETED", "EXPIRED"):
            with self.subTest(status=status):
                self.service.return_value = {
                    **self.success, "status": status,
                    "checkedInAt": "2030-01-06T14:01:00.123456+00:00",
                }

                response = self.client.post(self.url, json=self.body, headers=self.headers)

                self.assert_status(response, 200)
                self.assertEqual(response.json(), {**self.success, "status": status})
                self.resource_lookup.assert_not_called()

    def test_invalid_body_shapes_types_length_and_unknown_fields_are_rejected(self):
        bodies = [
            None, [], {}, {"qrPayload": None}, {"qrPayload": 123},
            {"qrPayload": True}, {"qrPayload": []}, {"qrPayload": "x" * 25},
            {"qr_payload": "room:123"},
        ]
        for field, value in (
            ("userId", 99), ("resourceId", 123), ("status", "ACTIVE"),
            ("checkedInAt", "2030-01-06T14:01:00Z"), ("repeat", True),
        ):
            bodies.append({**self.body, field: value})
        for body in bodies:
            with self.subTest(body=body):
                response = self.client.post(self.url, json=body, headers=self.headers)

                self.assert_status(response, 422)
                self.assertEqual(response.json()["detail"]["code"], "VALIDATION_ERROR")
                self.assertTrue(response.json()["detail"]["fieldErrors"])
                self.service.assert_not_called()
                self.resource_lookup.assert_not_called()

    def test_malformed_json_is_rejected(self):
        response = self.client.post(
            self.url, content='{"qrPayload":',
            headers={**self.headers, "Content-Type": "application/json"},
        )

        self.assert_status(response, 422)
        self.assertEqual(response.json()["detail"]["code"], "VALIDATION_ERROR")
        self.service.assert_not_called()

    def test_invalid_path_ids_are_rejected_before_service(self):
        for reservation_id in ("0", "-1", "9223372036854775808", "abc", "1.5"):
            with self.subTest(reservation_id=reservation_id):
                response = self.client.post(
                    f"/api/v1/reservations/{reservation_id}/check-in",
                    json=self.body, headers=self.headers,
                )

                self.assert_status(response, 422)
                self.assertEqual(response.json()["detail"]["code"], "VALIDATION_ERROR")
                self.service.assert_not_called()
                self.resource_lookup.assert_not_called()

    def test_path_boundaries_preserve_exact_bigint_ids(self):
        for reservation_id in ("1", "9223372036854775807"):
            with self.subTest(reservation_id=reservation_id):
                self.service.return_value = {**self.success, "id": reservation_id}
                response = self.client.post(
                    f"/api/v1/reservations/{reservation_id}/check-in",
                    json=self.body, headers=self.headers,
                )

                self.assert_status(response, 200)
                self.assertEqual(response.json()["id"], reservation_id)
                self.assertEqual(self.service.call_args.args[2], int(reservation_id))

    def test_payload_semantics_are_delegated_to_service(self):
        # The route validates shape only; malformed/wrong-room distinctions
        # remain in the service, including empty strings and 24-char payloads.
        for payload in ("", "not-a-room", "x" * 24):
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.url, json={"qrPayload": payload}, headers=self.headers,
                )

                self.assert_status(response, 200)
                self.assertEqual(self.service.call_args.args[3], payload)

    def test_missing_and_malformed_credentials_never_reach_backend_or_service(self):
        cases = [
            ({}, "AUTHENTICATION_REQUIRED"),
            ({"Authorization": "Basic abc"}, "INVALID_TOKEN"),
            ({"Authorization": "Bearer"}, "INVALID_TOKEN"),
            ({"Authorization": "Bearer one two"}, "INVALID_TOKEN"),
            ([("Authorization", "Bearer one"), ("Authorization", "Bearer two")], "INVALID_TOKEN"),
        ]
        for headers, code in cases:
            with self.subTest(headers=headers):
                response = self.client.post(self.url, json=self.body, headers=headers)

                self.assert_status(response, 401)
                self.assertEqual(response.json()["detail"]["code"], code)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
                self.assertEqual(self.backend_requests, [])
                self.service.assert_not_called()
                self.resource_lookup.assert_not_called()

    def test_backend_rejected_credentials_are_unauthorized(self):
        # The backend uses 401 for invalid/expired tokens and inactive accounts.
        self.backend_status = 401
        response = self.client.post(self.url, json=self.body, headers=self.headers)

        self.assert_status(response, 401)
        self.assertEqual(response.json()["detail"]["code"], "INVALID_OR_INACTIVE_ACCOUNT")
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.service.assert_not_called()
        self.resource_lookup.assert_not_called()

    def test_account_verification_failures_are_retryable(self):
        for failure in (None, httpx.ConnectError, httpx.ReadTimeout):
            with self.subTest(failure=failure):
                self.backend_status = 500
                self.backend_failure = failure
                response = self.client.post(self.url, json=self.body, headers=self.headers)

                self.assert_status(response, 503)
                detail = response.json()["detail"]
                self.assertEqual(detail["code"], "ACCOUNT_CHECK_UNAVAILABLE")
                self.assertTrue(detail["retryable"])
                self.assertEqual(response.headers["Retry-After"], "5")
                self.service.assert_not_called()
                self.resource_lookup.assert_not_called()

    def test_service_errors_preserve_status_and_envelope(self):
        from app.modules.reservations.errors import reservation_error

        cases = (
            (404, "RESERVATION_NOT_FOUND"), (422, "INVALID_ROOM_QR"),
            (409, "ROOM_QR_MISMATCH"), (409, "RESOURCE_NOT_ROOM"),
            (409, "ROOM_DISABLED"), (409, "ROOM_UNAVAILABLE"),
            (404, "RESOURCE_NOT_FOUND"), (409, "RESERVATION_NOT_CHECKIN_ELIGIBLE"),
            (409, "CHECKIN_NOT_STARTED"), (409, "CHECKIN_WINDOW_CLOSED"),
            (500, "INTERNAL_ERROR"),
        )
        for status, code in cases:
            with self.subTest(code=code):
                error = reservation_error(status, code, "Service rejection.")
                self.service.side_effect = error

                response = self.client.post(self.url, json=self.body, headers=self.headers)

                self.assert_status(response, status)
                self.assertEqual(response.json(), {"detail": error.detail})

    def test_resource_service_errors_preserve_retry_and_auth_headers(self):
        from app.modules.reservations.errors import reservation_error
        from app.resources import resource_service_unavailable

        unauthorized = reservation_error(
            401, "INVALID_OR_INACTIVE_ACCOUNT", "Please sign in again.",
        )
        unauthorized.headers = {"WWW-Authenticate": "Bearer"}
        for error in (resource_service_unavailable(), unauthorized):
            with self.subTest(status=error.status_code):
                self.service.side_effect = error

                response = self.client.post(self.url, json=self.body, headers=self.headers)

                self.assert_status(response, error.status_code)
                self.assertEqual(response.json(), {"detail": error.detail})
                for name, value in error.headers.items():
                    self.assertEqual(response.headers[name], value)

    def test_unexpected_service_failure_is_generic(self):
        self.service.side_effect = RuntimeError("Sensitive database details")
        response = self.client.post(self.url, json=self.body, headers=self.headers)

        self.assert_status(response, 500)
        self.assertEqual(response.json(), {"detail": {
            "code": "INTERNAL_ERROR",
            "message": "Something went wrong. Please try again.",
            "fieldErrors": [],
        }})
        self.assertNotIn("Sensitive database details", response.text)

    def test_invalid_service_response_is_generic(self):
        for invalid in (
            {**self.success, "status": "CONFIRMED"},
            {**self.success, "checkedInAt": "2030-01-06T14:01:00"},
            {"id": "42", "status": "ACTIVE"},
        ):
            with self.subTest(invalid=invalid):
                self.service.return_value = invalid

                response = self.client.post(self.url, json=self.body, headers=self.headers)

                self.assert_status(response, 500)
                self.assertEqual(response.json()["detail"]["code"], "INTERNAL_ERROR")
