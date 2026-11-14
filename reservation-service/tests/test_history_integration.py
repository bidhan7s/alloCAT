"""Exercise history authentication and resource APIs with simulated responses."""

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


START = datetime(2030, 1, 6, 9, tzinfo=UTC)
END = START + timedelta(hours=1)


class HistoryIntegrationTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.core.db import get_db
            from app.main import app

        self.requests = []
        self.clients = []
        self.account_response = httpx.Response(
            200, json={"id": "17", "role": "student"},
        )
        self.summary = {
            "id": "12", "name": "Study room", "kind": "ROOM", "location": "Library",
        }
        self.resource_response = httpx.Response(
            200, json={**self.summary, "status": "RETIRED"},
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

        self.rows = []
        self.db = Mock(spec=Session)
        self.db.scalars.return_value.all.side_effect = lambda: self.rows
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )
        previous = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous)
        # Keep the actual account check, history query, and resource adapter.
        app.dependency_overrides = {
            get_db: lambda: self.db,
            get_settings: lambda: settings,
            get_backend_client: backend_client,
        }
        self.client = self.enterContext(TestClient(app))
        self.headers = {"Authorization": "Bearer existing-token"}

    def reservation(self, reservation_id=42, start=START):
        return SimpleNamespace(
            id=reservation_id, user_id=17, resource_id=12,
            start_time=start, end_time=start + timedelta(hours=1), status="CONFIRMED",
            checkin_deadline=start + timedelta(minutes=23),
        )

    def get(self):
        return self.client.get("/api/v1/reservations", headers=self.headers)

    def assert_read_only(self):
        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()
        self.db.delete.assert_not_called()

    def test_student_history_has_summaries_and_reuses_resource_lookup(self):
        self.rows = [self.reservation(43, END), self.reservation()]
        response = self.get()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json(), {"items": [
            {
                "id": "43", "resourceId": "12", "resource": self.summary,
                "startTime": "2030-01-06T10:00:00Z",
                "endTime": "2030-01-06T11:00:00Z", "status": "CONFIRMED",
                "checkinDeadline": "2030-01-06T10:23:00Z",
            },
            {
                "id": "42", "resourceId": "12", "resource": self.summary,
                "startTime": "2030-01-06T09:00:00Z",
                "endTime": "2030-01-06T10:00:00Z", "status": "CONFIRMED",
                "checkinDeadline": "2030-01-06T09:23:00Z",
            },
        ]})
        self.assertEqual(
            [request.url.path for request in self.requests],
            ["/api/v1/users/me", "/api/v1/resources/12"],
        )
        for request in self.requests:
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
        self.assertEqual(len(self.clients), 1)
        self.assertTrue(self.clients[0].is_closed)
        self.assert_read_only()

    def test_student_history_includes_no_show_reservation_with_room_details(self):
        reservation = self.reservation()
        reservation.status = "NO_SHOW"
        self.rows = [reservation]

        response = self.get()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"items": [{
            "id": "42",
            "resourceId": "12",
            "resource": self.summary,
            "startTime": "2030-01-06T09:00:00Z",
            "endTime": "2030-01-06T10:00:00Z",
            "status": "NO_SHOW",
            "checkinDeadline": "2030-01-06T09:23:00Z",
        }]})
        self.assert_read_only()

    def test_equipment_history_returns_null_checkin_deadline(self):
        reservation = self.reservation()
        reservation.checkin_deadline = None
        self.rows = [reservation]
        self.resource_response = httpx.Response(
            200, json={**self.summary, "kind": "EQUIPMENT", "status": "ACTIVE"},
        )

        response = self.get()

        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["items"][0]
        self.assertEqual(item["resource"]["kind"], "EQUIPMENT")
        self.assertIn("checkinDeadline", item)
        self.assertIsNone(item["checkinDeadline"])
        self.assert_read_only()

    def test_empty_history_does_not_call_resource_api(self):
        self.resource_response = httpx.Response(500)
        response = self.get()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"items": []})
        self.assertEqual(
            [request.url.path for request in self.requests], ["/api/v1/users/me"],
        )
        self.assert_read_only()

    def test_missing_or_malformed_token_does_not_query_history(self):
        for headers in ({}, {"Authorization": "Basic abc"}):
            with self.subTest(headers=headers):
                response = self.client.get("/api/v1/reservations", headers=headers)

                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
                self.assertEqual(self.requests, [])
                self.db.scalars.assert_not_called()
                self.assert_read_only()

    def test_administrator_history_uses_verified_owner_not_query_parameter(self):
        self.account_response = httpx.Response(
            200, json={"id": "17", "role": "administrator"},
        )
        self.rows = [self.reservation()]
        response = self.client.get(
            "/api/v1/reservations?userId=99", headers=self.headers,
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["items"][0]["id"], "42")
        statement = self.db.scalars.call_args.args[0]
        self.assertIn("reservations.user_id =", str(statement))
        self.assertEqual(statement.compile().params["user_id_1"], 17)
        self.assert_read_only()

    def test_account_failures_stop_before_history_query(self):
        cases = [
            (httpx.Response(401), 401),
            (httpx.Response(500), 503),
            (httpx.Response(200, json={"id": "17"}), 503),
        ]
        for upstream, expected in cases:
            with self.subTest(status=upstream.status_code, body=upstream.text):
                self.requests.clear()
                self.account_response = upstream
                response = self.get()

                self.assertEqual(response.status_code, expected)
                self.assertEqual(
                    [request.url.path for request in self.requests],
                    ["/api/v1/users/me"],
                )
                self.db.scalars.assert_not_called()
                self.assert_read_only()

    def test_confirmed_missing_resource_keeps_history_with_null_summary(self):
        self.rows = [self.reservation(43, END), self.reservation()]
        self.resource_response = httpx.Response(
            404, json={"detail": {"code": "RESOURCE_NOT_FOUND"}},
        )
        response = self.get()

        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertEqual([item["id"] for item in items], ["43", "42"])
        self.assertTrue(all(item["resource"] is None for item in items))
        self.assertTrue(all(item["resourceId"] == "12" for item in items))
        self.assertEqual([item["checkinDeadline"] for item in items], [
            "2030-01-06T10:23:00Z", "2030-01-06T09:23:00Z",
        ])
        self.assertEqual(len(self.requests), 2)
        self.assert_read_only()

    def test_resource_outage_or_unusable_summary_is_retryable(self):
        self.rows = [self.reservation()]
        responses = [
            httpx.Response(500),
            httpx.Response(404, json={"detail": "Not Found"}),
            httpx.Response(200, content="not JSON"),
            httpx.Response(200, json={**self.summary, "id": "13"}),
            httpx.Response(200, json={**self.summary, "location": None}),
        ]
        for upstream in responses:
            with self.subTest(status=upstream.status_code, body=upstream.text):
                self.resource_response = upstream
                response = self.get()

                self.assertEqual(response.status_code, 503)
                self.assertEqual(
                    response.json()["detail"]["code"], "RESOURCE_SERVICE_UNAVAILABLE",
                )
                self.assertTrue(response.json()["detail"]["retryable"])
                self.assertEqual(response.headers["Retry-After"], "5")
                self.assert_read_only()

    def test_resource_timeout_does_not_erase_history(self):
        self.rows = [self.reservation()]
        self.resource_error = httpx.ReadTimeout
        response = self.get()

        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()["detail"]["retryable"])
        self.assert_read_only()

    def test_token_rejected_by_resource_api_stays_unauthorized(self):
        self.rows = [self.reservation()]
        self.resource_response = httpx.Response(401)
        response = self.get()

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assert_read_only()

    def test_current_role_is_checked_again_on_the_next_request(self):
        self.assertEqual(self.get().status_code, 200)
        self.account_response = httpx.Response(
            200, json={"id": "17", "role": "administrator"},
        )

        self.assertEqual(self.get().status_code, 200)
        self.assertEqual(
            [request.url.path for request in self.requests],
            ["/api/v1/users/me", "/api/v1/users/me"],
        )
        self.assertEqual(self.db.scalars.call_count, 2)
        self.assert_read_only()

    def test_inactive_account_cannot_read_history_after_successful_request(self):
        self.assertEqual(self.get().status_code, 200)
        self.account_response = httpx.Response(401)

        self.assertEqual(self.get().status_code, 401)
        self.db.scalars.assert_called_once()
        self.assert_read_only()
