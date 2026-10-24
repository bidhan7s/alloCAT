"""Availability HTTP behavior with real authentication adapters and a simulated DB."""

import os
import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.auth import get_backend_client
from app.core.config import Settings, get_settings


PATH = "/api/v1/reservations/availability"
MAX_ID = 9223372036854775807


class AvailabilityApiTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.core.db import get_db
            from app.main import app

        self.requests = []
        self.clients = []
        self.account_response = httpx.Response(200, json={"id": "17", "role": "student"})
        self.account_error = None

        def handler(request):
            self.requests.append(request)
            self.assertEqual(request.url.path, "/api/v1/users/me")
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            if self.account_error is not None:
                raise self.account_error("Account check failed", request=request)
            return self.account_response

        def backend_client():
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                self.clients.append(client)
                yield client

        self.blocked = [101]
        self.db = Mock(spec=Session)
        self.db.scalars.side_effect = lambda statement: iter(self.blocked)
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        # Keep the real token check, account adapter, endpoint, and query helper.
        app.dependency_overrides = {
            get_db: lambda: self.db,
            get_settings: lambda: settings,
            get_backend_client: backend_client,
        }
        self.client = self.enterContext(TestClient(app))
        self.headers = {"Authorization": "Bearer existing-token"}
        self.body = {
            "resourceIds": [101, 102],
            "startTime": "2030-01-06T14:00:00-05:00",
            "endTime": "2030-01-06T15:00:00-05:00",
        }

    def post(self, **changes):
        return self.client.post(PATH, headers=self.headers, json={**self.body, **changes})

    def assert_read_only(self):
        self.db.add.assert_not_called()
        self.db.delete.assert_not_called()
        self.db.commit.assert_not_called()

    def assert_validation_failure(self, response):
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(response.json()["detail"]["code"], "VALIDATION_ERROR")
        self.assertTrue(response.json()["detail"]["fieldErrors"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.db.scalars.assert_not_called()
        self.assert_read_only()

    def test_both_roles_get_boolean_results_and_utc_window_without_booking_details(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.account_response = httpx.Response(200, json={"id": "17", "role": role})
                self.requests.clear()
                self.clients.clear()
                self.db.reset_mock()

                response = self.post()

                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {
                    "startTime": "2030-01-06T19:00:00Z",
                    "endTime": "2030-01-06T20:00:00Z",
                    "items": [
                        {"resourceId": "101", "isAvailable": False},
                        {"resourceId": "102", "isAvailable": True},
                    ],
                })
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(len(self.requests), 1)
                self.assertEqual(len(self.clients), 1)
                self.assertTrue(self.clients[0].is_closed)
                self.db.scalars.assert_called_once()
                self.assert_read_only()

    def test_duplicate_ids_return_one_item_each_in_first_occurrence_order(self):
        response = self.post(resourceIds=[102, 101, 102])

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["items"], [
            {"resourceId": "102", "isAvailable": True},
            {"resourceId": "101", "isAvailable": False},
        ])
        self.db.scalars.assert_called_once()

    def test_batch_boundaries_and_largest_bigint_are_accepted(self):
        for ids in ([101], list(range(1, 501)), [MAX_ID]):
            with self.subTest(size=len(ids)):
                self.db.reset_mock()
                response = self.post(resourceIds=ids)

                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(
                    [item["resourceId"] for item in response.json()["items"]],
                    [str(resource_id) for resource_id in ids],
                )
                self.db.scalars.assert_called_once()
                self.assert_read_only()

    def test_invalid_ids_and_oversized_raw_batches_never_query_allocations(self):
        invalid = [
            [], [0], [-1], [True], [1.0], ["1"], [None], [MAX_ID + 1],
            [101] * 501, list(range(1, 502)), None, 101, "101", {},
        ]
        for ids in invalid:
            with self.subTest(ids=str(ids)[:70]):
                self.assert_validation_failure(self.post(resourceIds=ids))

    def test_missing_and_unknown_fields_never_query_allocations(self):
        bodies = [
            {key: value for key, value in self.body.items() if key != missing}
            for missing in self.body
        ]
        bodies.extend([
            {**self.body, "userId": 99},
            {**self.body, "resource_ids": [101]},
            {}, [], None,
        ])
        for body in bodies:
            with self.subTest(body=body):
                response = self.client.post(PATH, headers=self.headers, json=body)
                self.assert_validation_failure(response)

    def test_invalid_timestamps_and_intervals_never_query_allocations(self):
        cases = [
            {field: value}
            for field in ("startTime", "endTime")
            for value in (None, True, 1893938400, "invalid", "2030-01-06", "2030-01-06T14:00:00")
        ]
        cases.extend([
            {"endTime": self.body["startTime"]},
            {"endTime": "2030-01-06T13:00:00-05:00"},
            {"endTime": "2030-01-06T19:00:00Z"},  # Same instant, different offset.
        ])
        for changes in cases:
            with self.subTest(changes=changes):
                self.assert_validation_failure(self.post(**changes))

    def test_interval_order_is_compared_as_instants_across_offsets(self):
        response = self.post(endTime="2030-01-06T20:00:00Z")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["startTime"], "2030-01-06T19:00:00Z")
        self.assertEqual(response.json()["endTime"], "2030-01-06T20:00:00Z")

    def test_dates_outside_utc_representation_return_validation_errors(self):
        for field in ("startTime", "endTime"):
            for value in ("0001-01-01T00:00:00+01:00", "9999-12-31T23:59:00-01:00"):
                with self.subTest(field=field, value=value):
                    self.assert_validation_failure(self.post(**{field: value}))

    def test_allocation_reads_do_not_apply_catalog_booking_eligibility_rules(self):
        response = self.post(
            startTime="2000-01-01T14:01:00Z", endTime="2000-01-01T14:02:00Z",
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assert_read_only()

    def test_missing_or_malformed_credentials_stop_before_account_and_database_calls(self):
        headers = [
            {}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer"},
            {"Authorization": "Bearer token with spaces"},
            [("Authorization", "Bearer existing-token"), ("Authorization", "Bearer other")],
        ]
        for value in headers:
            with self.subTest(headers=value):
                response = self.client.post(PATH, headers=value, json=self.body)

                self.assertEqual(response.status_code, 401, response.text)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(self.requests, [])
                self.db.scalars.assert_not_called()
                self.assert_read_only()

    def test_rejected_or_inactive_account_stops_before_query(self):
        self.account_response = httpx.Response(401)
        response = self.post()

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"]["code"], "INVALID_OR_INACTIVE_ACCOUNT")
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.db.scalars.assert_not_called()

    def test_failed_or_unusable_account_checks_are_retryable_without_reading_allocations(self):
        cases = [
            httpx.Response(500), httpx.Response(302, headers={"Location": "/login"}),
            httpx.Response(200, content="not JSON"),
            httpx.Response(200, json={"id": "17"}),
            httpx.Response(200, json={"id": "17", "role": "unsupported"}),
        ]
        for upstream in cases:
            with self.subTest(status=upstream.status_code, body=upstream.text):
                self.account_response = upstream
                response = self.post()

                self.assertEqual(response.status_code, 503, response.text)
                self.assertEqual(response.json()["detail"]["code"], "ACCOUNT_CHECK_UNAVAILABLE")
                self.assertTrue(response.json()["detail"]["retryable"])
                self.assertEqual(response.headers["Retry-After"], "5")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.db.scalars.assert_not_called()
                self.assert_read_only()

    def test_account_timeout_stops_before_query(self):
        self.account_error = httpx.ReadTimeout
        response = self.post()

        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.headers["Retry-After"], "5")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.db.scalars.assert_not_called()

    def test_account_is_verified_again_on_each_request(self):
        self.assertEqual(self.post().status_code, 200)
        self.account_response = httpx.Response(401)

        self.assertEqual(self.post().status_code, 401)
        self.assertEqual(len(self.requests), 2)
        self.db.scalars.assert_called_once()

    def test_database_unavailability_returns_retryable_503_without_results(self):
        failures = [
            OperationalError("SELECT", {}, RuntimeError("private database details")),
            InterfaceError("SELECT", {}, RuntimeError("private database details")),
            DisconnectionError("private database details"),
            TimeoutError("private database details"),
        ]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                self.db.scalars.side_effect = failure
                response = self.post()

                self.assertEqual(response.status_code, 503, response.text)
                self.assertEqual(response.json(), {"detail": {
                    "code": "AVAILABILITY_CHECK_UNAVAILABLE",
                    "message": "Availability could not be checked. Please try again.",
                    "fieldErrors": [], "retryable": True,
                }})
                self.assertEqual(response.headers["Retry-After"], "5")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assert_read_only()

    def test_unexpected_failure_returns_generic_500_without_claiming_availability(self):
        self.db.scalars.side_effect = RuntimeError("private database details")
        response = self.post()

        self.assertEqual(response.status_code, 500, response.text)
        self.assertEqual(response.json()["detail"]["code"], "INTERNAL_ERROR")
        self.assertNotIn("private database details", response.text)
        self.assertNotIn("items", response.json())
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assert_read_only()
