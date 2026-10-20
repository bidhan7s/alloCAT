import unittest

import httpx
from fastapi import HTTPException

from app.accounts import fetch_current_account
from app.core.config import Settings


class AccountLookupTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            database_url=(
                "postgresql+psycopg://unused:unused@localhost/unused"
            ),
            backend_api_url="http://backend:8000",
            backend_timeout_seconds=2,
        )

    def fetch(self, handler):
        with httpx.Client(
            transport=httpx.MockTransport(handler),
        ) as client:
            return fetch_current_account(
                "existing-token", client, self.settings,
            )

    def test_forwards_token_and_accepts_both_roles(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                def handler(request):
                    self.assertEqual(
                        str(request.url),
                        "http://backend:8000/api/v1/users/me",
                    )
                    self.assertEqual(
                        request.headers["Authorization"],
                        "Bearer existing-token",
                    )
                    return httpx.Response(
                        200, json={"id": "17", "role": role},
                    )

                account = self.fetch(handler)
                self.assertEqual(account.id, "17")
                self.assertEqual(account.role, role)

    def test_rejected_token_returns_401(self):
        with self.assertRaises(HTTPException) as caught:
            self.fetch(lambda request: httpx.Response(401))

        self.assertEqual(caught.exception.status_code, 401)
        self.assertEqual(
            caught.exception.headers["WWW-Authenticate"],
            "Bearer",
        )

    def test_unusable_responses_return_retryable_503(self):
        responses = [
            httpx.Response(500),
            httpx.Response(302, headers={"Location": "/login"}),
            httpx.Response(200, content="not JSON"),
            httpx.Response(200, json=[]),
            httpx.Response(200, json={"id": "17"}),
            httpx.Response(200, json={"id": "0", "role": "student"}),
            httpx.Response(200, json={"id": 17, "role": "student"}),
            httpx.Response(
                200,
                json={"id": "9223372036854775808", "role": "student"},
            ),
            httpx.Response(200, json={"id": "17", "role": "unknown"}),
        ]

        for response in responses:
            with self.subTest(response=response):
                with self.assertRaises(HTTPException) as caught:
                    self.fetch(lambda request: response)

                error = caught.exception
                self.assertEqual(error.status_code, 503)
                self.assertTrue(error.detail["retryable"])
                self.assertEqual(error.headers["Retry-After"], "5")

    def test_network_failures_return_retryable_503(self):
        for error_type in (httpx.ConnectError, httpx.ReadTimeout):
            with self.subTest(error_type=error_type):
                def handler(request):
                    raise error_type("Unavailable", request=request)

                with self.assertRaises(HTTPException) as caught:
                    self.fetch(handler)

                self.assertEqual(caught.exception.status_code, 503)
                self.assertTrue(caught.exception.detail["retryable"])