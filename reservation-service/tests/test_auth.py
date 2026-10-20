import unittest
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.accounts import CurrentAccount
from app.auth import (
    get_backend_client,
    get_current_account,
    require_student,
)
from app.core.config import Settings, get_settings


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.response = httpx.Response(
            200, json={"id": "17", "role": "student"},
        )

        def handler(request):
            self.requests.append(request)
            return self.response

        backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        settings = Settings(
            _env_file=None,
            database_url=(
                "postgresql+psycopg://unused:unused@localhost/unused"
            ),
            backend_api_url="http://backend:8000",
        )

        app = FastAPI()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_backend_client] = (
            lambda: backend_client
        )

        @app.get("/account")
        def account_route(
            account: Annotated[
                CurrentAccount, Depends(get_current_account)
            ],
        ):
            return account

        @app.get("/student")
        def student_route(
            account: Annotated[
                CurrentAccount, Depends(require_student)
            ],
        ):
            return account

        self.client = self.enterContext(TestClient(app))
        self.headers = {"Authorization": "Bearer existing-token"}

    def test_current_account_accepts_both_roles(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.requests.clear()
                self.response = httpx.Response(
                    200, json={"id": "17", "role": role},
                )

                response = self.client.get(
                    "/account", headers=self.headers,
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json(), {"id": "17", "role": role},
                )
                self.assertEqual(len(self.requests), 1)
                self.assertEqual(
                    self.requests[0].headers["Authorization"],
                    "Bearer existing-token",
                )

    def test_missing_or_malformed_token_never_calls_backend(self):
        cases = [
            {},
            {"Authorization": "Basic abc"},
            {"Authorization": "Bearer"},
            {"Authorization": "Bearer one two"},
            [
                ("Authorization", "Bearer one"),
                ("Authorization", "Bearer two"),
            ],
        ]

        for headers in cases:
            with self.subTest(headers=headers):
                self.requests.clear()
                response = self.client.get("/account", headers=headers)

                self.assertEqual(response.status_code, 401)
                self.assertEqual(
                    response.headers["WWW-Authenticate"], "Bearer",
                )
                self.assertEqual(self.requests, [])

    def test_student_only_permission(self):
        response = self.client.get("/student", headers=self.headers)
        self.assertEqual(response.status_code, 200)

        self.response = httpx.Response(
            200, json={"id": "17", "role": "administrator"},
        )
        response = self.client.get("/student", headers=self.headers)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"]["code"],
            "STUDENT_ROLE_REQUIRED",
        )

    def test_backend_failures_keep_the_correct_status(self):
        for upstream_status, expected_status in [(401, 401), (500, 503)]:
            with self.subTest(upstream_status=upstream_status):
                self.response = httpx.Response(upstream_status)
                response = self.client.get(
                    "/account", headers=self.headers,
                )

                self.assertEqual(response.status_code, expected_status)
                if expected_status == 503:
                    self.assertTrue(
                        response.json()["detail"]["retryable"]
                    )
                    self.assertEqual(
                        response.headers["Retry-After"], "5",
                    )
