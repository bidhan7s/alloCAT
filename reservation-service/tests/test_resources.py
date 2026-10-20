"""Resource API lookups using simulated backend responses."""

import unittest

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.resources import fetch_booking_resource, fetch_resource_summary


class ResourceLookupTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
            backend_timeout_seconds=2,
        )
        self.resource = {"id": "12", "status": "ACTIVE", "kind": "ROOM"}
        self.summary = {
            "id": "12", "name": "Quiet study room", "kind": "ROOM",
            "location": "Library, floor 2",
        }

    def fetch(self, handler, lookup=fetch_booking_resource):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return lookup(
                12, "existing-token", client, self.settings,
            )

    def assert_retryable(self, handler, lookup=fetch_booking_resource):
        with self.assertRaises(HTTPException) as caught:
            self.fetch(handler, lookup)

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

        for lookup in (fetch_booking_resource, fetch_resource_summary):
            with self.subTest(lookup=lookup.__name__):
                self.assertIsNone(self.fetch(lambda request: response, lookup))

    def test_rejected_token_stays_unauthorized(self):
        for lookup in (fetch_booking_resource, fetch_resource_summary):
            with self.subTest(lookup=lookup.__name__):
                with self.assertRaises(HTTPException) as caught:
                    self.fetch(lambda request: httpx.Response(401), lookup)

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
            for lookup in (fetch_booking_resource, fetch_resource_summary):
                with self.subTest(
                    status=response.status_code, body=response.text,
                    lookup=lookup.__name__,
                ):
                    self.assert_retryable(lambda request: response, lookup)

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
            for lookup in (fetch_booking_resource, fetch_resource_summary):
                with self.subTest(error_type=error_type, lookup=lookup.__name__):
                    def handler(request):
                        raise error_type("Backend unavailable", request=request)

                    self.assert_retryable(handler, lookup)

    def test_summary_forwards_token_and_returns_only_display_fields(self):
        for kind in ("ROOM", "EQUIPMENT"):
            with self.subTest(kind=kind):
                requests = []
                expected = {**self.summary, "kind": kind}

                def handler(request):
                    requests.append(request)
                    self.assertEqual(
                        str(request.url), "http://backend:8000/api/v1/resources/12",
                    )
                    self.assertEqual(
                        request.headers["Authorization"], "Bearer existing-token",
                    )
                    self.assertEqual(request.extensions["timeout"]["read"], 2)
                    return httpx.Response(200, json={
                        **expected, "status": "ACTIVE", "category": "study_room",
                    })

                summary = self.fetch(handler, fetch_resource_summary)

                self.assertEqual(summary.model_dump(), expected)
                self.assertEqual(len(requests), 1)

    def test_summary_does_not_require_resource_to_be_bookable(self):
        for status in ("ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED", None):
            with self.subTest(status=status):
                body = dict(self.summary)
                if status is not None:
                    body["status"] = status
                summary = self.fetch(
                    lambda request: httpx.Response(200, json=body),
                    fetch_resource_summary,
                )

                self.assertEqual(summary.model_dump(), self.summary)

    def test_unusable_summary_is_retryable(self):
        bodies = [
            None,
            [],
            {},
            {**self.summary, "id": "13"},
            {**self.summary, "id": 12},
            {**self.summary, "id": "012"},
            {**self.summary, "kind": "UNKNOWN"},
        ]
        for field in ("id", "name", "kind", "location"):
            bodies.append({
                key: value for key, value in self.summary.items() if key != field
            })
        for field in ("name", "location"):
            for value in (None, 123, "", "   ", "x" * 121):
                bodies.append({**self.summary, field: value})

        for body in bodies:
            with self.subTest(body=body):
                self.assert_retryable(
                    lambda request: httpx.Response(200, json=body),
                    fetch_resource_summary,
                )

        self.assert_retryable(
            lambda request: httpx.Response(200, content="not JSON"),
            fetch_resource_summary,
        )
