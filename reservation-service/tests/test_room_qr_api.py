"""Printable room QR access through real auth and resource adapters."""

import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient


class RoomQrApiTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.auth import get_backend_client
            from app.core.config import Settings, get_settings
            from app.core.db import get_db
            from app.modules.reservations.router import reservations_router

        self.account = httpx.Response(200, json={"id": "17", "role": "student"})
        self.resource = httpx.Response(200, json={"id": "12", "kind": "ROOM", "status": "ACTIVE"})
        self.requests = []

        def handler(request):
            self.requests.append(request)
            self.assertEqual(request.headers["Authorization"], "Bearer existing-token")
            if request.url.path == "/api/v1/users/me":
                return self.account
            self.assertEqual(request.url.path, "/api/v1/resources/12")
            return self.resource

        client = self.enterContext(httpx.Client(transport=httpx.MockTransport(handler)))
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://unused:unused@localhost/unused",
            backend_api_url="http://backend:8000",
        )

        def unexpected_database():
            self.fail("Room QR rendering must not access reservation storage")

        app = FastAPI()
        app.include_router(reservations_router)
        app.dependency_overrides = {
            get_backend_client: lambda: client,
            get_settings: lambda: settings,
            get_db: unexpected_database,
        }
        self.client = self.enterContext(TestClient(app))
        self.headers = {"Authorization": "Bearer existing-token"}
        self.url = "/api/v1/reservations/rooms/12/qr"

    def test_room_returns_printable_svg_for_both_resource_reader_roles(self):
        from app.modules.reservations import qr

        for role in ("student", "administrator"):
            with self.subTest(role=role):
                self.account = httpx.Response(200, json={"id": "17", "role": role})
                self.requests.clear()
                with patch.object(qr.segno, "make_qr", wraps=qr.segno.make_qr) as make_qr:
                    response = self.client.get(self.url, headers=self.headers)

                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.headers["Content-Type"], "image/svg+xml")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                root = ET.fromstring(response.text)
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertGreaterEqual(int(root.attrib["width"]), 160)
                self.assertEqual(root.attrib["width"], root.attrib["height"])
                make_qr.assert_called_once_with("room:12")
                self.assertEqual([request.url.path for request in self.requests], [
                    "/api/v1/users/me", "/api/v1/resources/12",
                ])

    def test_equipment_is_rejected(self):
        self.resource = httpx.Response(200, json={"id": "12", "kind": "EQUIPMENT", "status": "ACTIVE"})

        response = self.client.get(self.url, headers=self.headers)

        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["detail"]["code"], "RESOURCE_NOT_ROOM")

    def test_missing_resource_returns_not_found(self):
        self.resource = httpx.Response(404, json={"detail": {"code": "RESOURCE_NOT_FOUND"}})

        response = self.client.get(self.url, headers=self.headers)

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()["detail"]["code"], "RESOURCE_NOT_FOUND")

    def test_unauthenticated_request_cannot_lookup_resource(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.requests, [])

    def test_inactive_account_cannot_lookup_resource(self):
        self.account = httpx.Response(401)

        response = self.client.get(self.url, headers=self.headers)

        self.assertEqual(response.status_code, 401)
        self.assertEqual([request.url.path for request in self.requests], ["/api/v1/users/me"])

    def test_resource_outage_remains_retryable(self):
        self.resource = httpx.Response(503)

        response = self.client.get(self.url, headers=self.headers)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["code"], "RESOURCE_SERVICE_UNAVAILABLE")
        self.assertTrue(response.json()["detail"]["retryable"])

    def test_invalid_resource_ids_are_rejected_before_lookup(self):
        for resource_id in ("0", "-1", "9223372036854775808", "invalid"):
            with self.subTest(resource_id=resource_id):
                self.requests.clear()
                response = self.client.get(
                    f"/api/v1/reservations/rooms/{resource_id}/qr", headers=self.headers,
                )

                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["detail"]["code"], "VALIDATION_ERROR")
                self.assertTrue(all(request.url.path == "/api/v1/users/me" for request in self.requests))
