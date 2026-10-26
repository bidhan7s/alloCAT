"""Trusted check-in identity and lazy resource lookup without a database."""

import unittest
from typing import Annotated
from unittest.mock import patch

import httpx
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.auth import get_backend_client
from app.core.config import Settings, get_settings
from app.modules.reservations.dependencies import CheckInContext, get_checkin_context
from app.resources import BookingResourceData, resource_service_unavailable


class CheckInContextTests(unittest.TestCase):
    def setUp(self):
        self.account = {"id": "17", "role": "student"}
        self.requests = []
        self.contexts = []

        def handler(request):
            self.requests.append(request)
            self.assertEqual(
                str(request.url), "http://backend:8000/api/v1/users/me",
            )
            self.assertEqual(
                request.headers["Authorization"], "Bearer existing-token",
            )
            return httpx.Response(200, json=self.account)

        self.backend_client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(handler))
        )
        self.settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )
        self.lookup = self.enterContext(patch(
            "app.modules.reservations.dependencies.fetch_booking_resource"
        ))

        app = FastAPI()
        app.dependency_overrides[get_settings] = lambda: self.settings
        app.dependency_overrides[get_backend_client] = lambda: self.backend_client

        @app.get("/context")
        def context_route(
            context: Annotated[CheckInContext, Depends(get_checkin_context)],
        ):
            self.contexts.append(context)
            return {"userId": context.user_id}

        self.client = self.enterContext(TestClient(app))

    def create_context(self):
        response = self.client.get(
            "/context", headers={"Authorization": "Bearer existing-token"},
        )
        self.assertEqual(response.status_code, 200)
        self.lookup.assert_not_called()
        return self.contexts[-1]

    def test_both_supported_roles_create_context_without_resource_lookup(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.account = {"id": "17", "role": role}
                self.requests.clear()

                context = self.create_context()

                self.assertIsInstance(context, CheckInContext)
                self.assertEqual(context.user_id, 17)
                self.assertEqual(len(self.requests), 1)

    def test_user_id_comes_from_verified_current_account(self):
        for account_id in ("17", "83"):
            with self.subTest(account_id=account_id):
                self.account = {"id": account_id, "role": "student"}

                context = self.create_context()

                self.assertEqual(context.user_id, int(account_id))
                self.assertIsInstance(context.user_id, int)

    def test_callback_forwards_requested_id_token_client_and_settings(self):
        context = self.create_context()

        for resource_id in (12, 29):
            with self.subTest(resource_id=resource_id):
                self.lookup.reset_mock()
                self.lookup.return_value = BookingResourceData(
                    id=str(resource_id), status="DISABLED", kind="ROOM",
                )

                resource = context.get_resource(resource_id)

                self.lookup.assert_called_once_with(
                    resource_id, "existing-token", self.backend_client,
                    self.settings,
                )
                self.assertEqual(resource.id, resource_id)
                self.assertEqual(resource.kind, "ROOM")
                self.assertEqual(resource.status, "DISABLED")

    def test_callback_preserves_missing_resource(self):
        context = self.create_context()
        self.lookup.return_value = None

        self.assertIsNone(context.get_resource(12))
        self.lookup.assert_called_once_with(
            12, "existing-token", self.backend_client, self.settings,
        )

    def test_callback_propagates_resource_service_error_unchanged(self):
        context = self.create_context()
        error = resource_service_unavailable()
        self.lookup.side_effect = error

        with self.assertRaises(HTTPException) as caught:
            context.get_resource(12)

        self.assertIs(caught.exception, error)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(
            caught.exception.detail["code"], "RESOURCE_SERVICE_UNAVAILABLE",
        )
        self.assertTrue(caught.exception.detail["retryable"])
        self.assertEqual(caught.exception.headers["Retry-After"], "5")
        self.lookup.assert_called_once_with(
            12, "existing-token", self.backend_client, self.settings,
        )
