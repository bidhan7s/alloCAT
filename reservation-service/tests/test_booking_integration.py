"""Exercise the real booking endpoint and API adapters without a live backend."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import get_backend_client
from app.core.config import Settings, get_settings


NOW = datetime(2030, 1, 5, 9, tzinfo=UTC)
START = NOW + timedelta(days=1)
END = START + timedelta(hours=1)


class BookingIntegrationTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.core.db import get_db
            from app.main import app
            from app.modules.reservations import service

        self.requests = []
        self.clients = []
        self.account_response = httpx.Response(
            200, json={"id": "17", "role": "student"},
        )
        self.resource_response = httpx.Response(
            200, json={"id": "12", "status": "ACTIVE", "kind": "ROOM"},
        )
        self.resource_error = None

        def handler(request):
            self.requests.append(request)
            if request.url.path == "/api/v1/users/me":
                return self.account_response
            self.assertEqual(request.url.path, "/api/v1/resources/12")
            if self.resource_error is not None:
                raise self.resource_error("Resource lookup failed", request=request)
            return self.resource_response

        def backend_client():
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                self.clients.append(client)
                yield client

        self.db = Mock(spec=Session)
        self.db.execute.return_value.first.return_value = None
        self.db.connection.return_value.get_isolation_level.return_value = "READ COMMITTED"
        self.db.connection.return_value.connection.dbapi_connection.autocommit = False
        self.db.scalar.return_value = 0

        def refresh(reservation):
            reservation.id = 42
            reservation.created_at = NOW
            reservation.status = "CONFIRMED"

        self.db.refresh.side_effect = refresh
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        # Keep the actual booking context, account lookup, and resource lookup.
        app.dependency_overrides = {
            get_db: lambda: self.db,
            get_settings: lambda: settings,
            get_backend_client: backend_client,
        }
        clock = self.enterContext(patch.object(service, "datetime"))
        clock.now.return_value = NOW
        self.client = self.enterContext(TestClient(app))
        self.headers = {"Authorization": "Bearer existing-token"}
        self.body = {
            "resourceId": 12,
            "startTime": START.isoformat(),
            "endTime": END.isoformat(),
        }

    def post(self, **changes):
        return self.client.post(
            "/api/v1/reservations",
            headers=self.headers,
            json={**self.body, **changes},
        )

    def assert_no_booking_saved(self):
        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_both_roles_book_for_the_verified_account(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.db.reset_mock()
                self.requests.clear()
                self.clients.clear()
                self.account_response = httpx.Response(
                    200, json={"id": "17", "role": role},
                )

                response = self.post()

                self.assertEqual(response.status_code, 201, response.text)
                self.assertEqual(response.json(), {
                    "id": "42", "userId": "17", "resourceId": "12",
                    "startTime": "2030-01-06T09:00:00Z",
                    "endTime": "2030-01-06T10:00:00Z",
                    "status": "CONFIRMED", "createdAt": "2030-01-05T09:00:00Z",
                })
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(
                    [request.url.path for request in self.requests],
                    ["/api/v1/users/me", "/api/v1/resources/12"],
                )
                for request in self.requests:
                    self.assertEqual(
                        request.headers["Authorization"], "Bearer existing-token",
                    )
                self.assertEqual(len(self.clients), 1)
                self.assertTrue(self.clients[0].is_closed)
                self.db.commit.assert_called_once()
                reservation = self.db.add.call_args.args[0]
                self.assertEqual(reservation.user_id, 17)
                self.assertEqual(reservation.allocation.resource_id, 12)

    def test_missing_token_is_unauthorized_without_backend_calls(self):
        response = self.client.post("/api/v1/reservations", json=self.body)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.requests, [])
        self.assert_no_booking_saved()

    def test_account_failure_stops_before_resource_lookup(self):
        for upstream, expected in ((401, 401), (500, 503)):
            with self.subTest(upstream=upstream):
                self.requests.clear()
                self.account_response = httpx.Response(upstream)
                response = self.post()

                self.assertEqual(response.status_code, expected)
                self.assertEqual(
                    [request.url.path for request in self.requests],
                    ["/api/v1/users/me"],
                )
                self.assert_no_booking_saved()

    def test_confirmed_missing_resource_returns_404(self):
        self.resource_response = httpx.Response(
            404, json={"detail": {"code": "RESOURCE_NOT_FOUND"}},
        )
        response = self.post()

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"]["code"], "RESOURCE_NOT_FOUND")
        self.assert_no_booking_saved()

    def test_inactive_resources_return_409(self):
        for status in ("DISABLED", "MAINTENANCE", "RETIRED"):
            with self.subTest(status=status):
                self.resource_response = httpx.Response(
                    200, json={"id": "12", "status": status, "kind": "ROOM"},
                )
                response = self.post()

                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.json()["detail"]["code"], "RESOURCE_UNAVAILABLE",
                )
                self.assert_no_booking_saved()

    def test_resource_outage_or_unusable_data_is_retryable(self):
        responses = [
            httpx.Response(500),
            httpx.Response(404, json={"detail": "Not Found"}),
            httpx.Response(200, content="not JSON"),
            httpx.Response(200, json={"id": "13", "status": "ACTIVE", "kind": "ROOM"}),
        ]
        for response in responses:
            with self.subTest(status=response.status_code, body=response.text):
                self.resource_response = response
                result = self.post()

                self.assertEqual(result.status_code, 503)
                self.assertTrue(result.json()["detail"]["retryable"])
                self.assertEqual(result.headers["Retry-After"], "5")
                self.assert_no_booking_saved()

    def test_resource_timeout_is_retryable_without_writing(self):
        self.resource_error = httpx.ReadTimeout
        response = self.post()

        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()["detail"]["retryable"])
        self.assert_no_booking_saved()

    def test_token_rejected_during_resource_lookup_stays_unauthorized(self):
        self.resource_response = httpx.Response(401)
        response = self.post()

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assert_no_booking_saved()

    def test_client_cannot_supply_a_different_owner(self):
        response = self.post(userId=999)

        self.assertEqual(response.status_code, 422)
        self.assert_no_booking_saved()
        self.assertEqual(
            [request.url.path for request in self.requests], ["/api/v1/users/me"],
        )

    def test_booking_rules_still_reject_short_duration(self):
        response = self.post(endTime=(START + timedelta(minutes=14)).isoformat())

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"]["code"], "DURATION_OUT_OF_RANGE")
        self.assert_no_booking_saved()

    def test_overlap_response_keeps_the_conflicting_interval(self):
        self.db.execute.return_value.first.return_value = SimpleNamespace(
            start_time=START, end_time=END,
        )
        response = self.post()

        self.assertEqual(response.status_code, 409)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "RESERVATION_CONFLICT")
        self.assertEqual(detail["details"], {
            "conflictingStart": START.isoformat(), "conflictingEnd": END.isoformat(),
        })
        self.assert_no_booking_saved()

    def test_both_roles_receive_the_same_account_limit_error_without_writes(self):
        self.db.scalar.return_value = 2
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.db.reset_mock()
                self.account_response = httpx.Response(200, json={"id": "17", "role": role})
                response = self.post()

                self.assertEqual(response.status_code, 409, response.text)
                self.assertEqual(response.json()["detail"]["code"], "RESERVATION_LIMIT_REACHED")
                self.assertIn("two", response.json()["detail"]["message"])
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assert_no_booking_saved()
                self.db.rollback.assert_called_once()
