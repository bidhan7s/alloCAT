"""Resource API lookups using simulated backend responses."""

import unittest

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.resources import fetch_booking_resource


class ResourceLookupTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
            backend_timeout_seconds=2,
        )
        self.resource = {"id": "12", "status": "ACTIVE", "kind": "ROOM"}

    def fetch(self, handler):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return fetch_booking_resource(
                12, "existing-token", client, self.settings,
            )

    def assert_retryable(self, handler):
        with self.assertRaises(HTTPException) as caught:
            self.fetch(handler)

        error = caught.exception
        self.assertEqual(error.status_code, 503)
        self.assertEqual(error.detail["code"], "RESOURCE_SERVICE_UNAVAILABLE")
        self.assertTrue(error.detail["retryable"])
        self.assertEqual(error.headers["Retry-After"], "5")

    def test_forwards_token_to_resource_detail_endpoint(self):
        def handler(request):
            self.assertEqual(
                str(request.url), "http://backend:8000/api/v1/resources/12",
            )
            self.assertEqual(
                request.headers["Authorization"], "Bearer existing-token",
            )
            self.assertEqual(request.extensions["timeout"]["read"], 2)
            return httpx.Response(200, json={**self.resource, "name": "Room 12"})

        resource = self.fetch(handler)

        self.assertEqual(resource.id, "12")
        self.assertEqual(resource.status, "ACTIVE")
        self.assertEqual(resource.kind, "ROOM")

    def test_preserves_resource_kind_and_inventory_status_for_booking_rules(self):
        for kind in ("ROOM", "EQUIPMENT"):
            for status in ("ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"):
                with self.subTest(kind=kind, status=status):
                    response = httpx.Response(
                        200, json={**self.resource, "kind": kind, "status": status},
                    )
                    resource = self.fetch(lambda request: response)

                    self.assertEqual(resource.kind, kind)
                    self.assertEqual(resource.status, status)

    def test_confirmed_missing_resource_returns_none(self):
        response = httpx.Response(
            404,
            json={"detail": {
                "code": "RESOURCE_NOT_FOUND",
                "message": "Resource not found.",
                "fieldErrors": [],
            }},
        )

        self.assertIsNone(self.fetch(lambda request: response))

    def test_rejected_token_stays_unauthorized(self):
        with self.assertRaises(HTTPException) as caught:
            self.fetch(lambda request: httpx.Response(401))

        self.assertEqual(caught.exception.status_code, 401)
        self.assertEqual(
            caught.exception.detail["code"], "INVALID_OR_INACTIVE_ACCOUNT",
        )
        self.assertEqual(
            caught.exception.headers["WWW-Authenticate"], "Bearer",
        )

    def test_unexpected_http_responses_are_retryable(self):
        responses = [
            httpx.Response(500),
            httpx.Response(503),
            httpx.Response(403),
            httpx.Response(302, headers={"Location": "/login"}),
            httpx.Response(404, json={"detail": "Not Found"}),
            httpx.Response(404, json=[]),
            httpx.Response(404, content="not JSON"),
        ]

        for response in responses:
            with self.subTest(status=response.status_code, body=response.text):
                self.assert_retryable(lambda request: response)

    def test_unusable_resource_data_is_retryable(self):
        bodies = [
            [],
            {},
            {**self.resource, "id": "13"},
            {**self.resource, "id": 12},
            {**self.resource, "id": "012"},
            {**self.resource, "id": "0"},
            {**self.resource, "id": "9223372036854775808"},
            {**self.resource, "kind": "UNKNOWN"},
            {**self.resource, "status": "UNKNOWN"},
            {**self.resource, "status": None},
        ]
        for field in ("id", "kind", "status"):
            bodies.append({key: value for key, value in self.resource.items() if key != field})

        for body in bodies:
            with self.subTest(body=body):
                self.assert_retryable(lambda request: httpx.Response(200, json=body))

        self.assert_retryable(lambda request: httpx.Response(200, content="not JSON"))

    def test_network_failures_are_retryable(self):
        for error_type in (httpx.ConnectError, httpx.ReadTimeout):
            with self.subTest(error_type=error_type):
                def handler(request):
                    raise error_type("Backend unavailable", request=request)

                self.assert_retryable(handler)
