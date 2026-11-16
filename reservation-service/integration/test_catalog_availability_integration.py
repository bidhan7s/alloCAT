"""Real HTTP availability checks against separate, disposable service databases."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from sqlalchemy import text

import test_backend_integration as backend_integration


CATALOG_PATHS = ("/api/v1/resources/availability", "/api/v1/resources")


class LiveCatalogAvailabilityTests(backend_integration.LiveServiceTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        url = os.getenv("LIVE_CATALOG_UNAVAILABLE_API_URL")
        if not url:
            raise unittest.SkipTest("Run using the SCRUM-72 compose.integration.yml stack")
        cls.catalog_unavailable = httpx.Client(base_url=url, timeout=5)
        cls.addClassCleanup(cls.catalog_unavailable.close)

    def setUp(self):
        super().setUp()
        self.category = f"scrum72-{uuid4().hex[:12]}"
        self.start = (datetime.now(UTC) + timedelta(days=1)).replace(
            hour=14, minute=0, second=0, microsecond=0,
        )
        self.end = self.start + timedelta(hours=1)

    def resource(self, name, kind="ROOM", **changes):
        return self.create_resource(
            kind, category=self.category, name=name, **changes,
        )

    def body(self, resource):
        return {
            "resourceId": int(resource["id"]),
            "startTime": self.start.isoformat(), "endTime": self.end.isoformat(),
        }

    def catalog(self, path, client=None, account="student", **changes):
        return (client or self.backend).get(
            path, headers=self.accounts[account]["headers"], params={
                "category": self.category,
                "startTime": self.start.isoformat(), "endTime": self.end.isoformat(),
                **changes,
            },
        )

    def assert_catalog(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def test_booking_cancellation_and_adjacent_slots_reach_both_catalog_paths(self):
        booked = self.resource("SCRUM-72 Alpha", features=["whiteboard"])
        free = self.resource("SCRUM-72 Beta", features=["whiteboard"])
        reservation = self.book(self.body(booked))
        self.assertEqual(reservation.status_code, 201, reservation.text)

        for path in CATALOG_PATHS:
            with self.subTest(path=path):
                body = self.assert_catalog(self.catalog(path, availableOnly="false"))
                self.assertEqual([(item["id"], item["isAvailable"]) for item in body["items"]], [
                    (free["id"], True), (booked["id"], False),
                ])
                available = self.assert_catalog(self.catalog(path, pageSize=1))
                self.assertEqual([item["id"] for item in available["items"]], [free["id"]])
                self.assertEqual(available["pagination"], {
                    "page": 1, "pageSize": 1, "totalItems": 1, "totalPages": 1,
                })
                adjacent = self.assert_catalog(self.catalog(
                    path, startTime=self.end.isoformat(),
                    endTime=(self.end + timedelta(hours=1)).isoformat(),
                ))
                self.assertEqual({item["id"] for item in adjacent["items"]}, {
                    booked["id"], free["id"],
                })

        cancellation = self.reservation.post(
            f"/api/v1/reservations/{reservation.json()['id']}/cancel",
            headers=self.accounts["student"]["headers"],
        )
        self.assertEqual(cancellation.status_code, 200, cancellation.text)
        self.wait_for_queue_release(reservation.json()["id"])
        for path in CATALOG_PATHS:
            body = self.assert_catalog(self.catalog(path))
            self.assertEqual(body["pagination"]["totalItems"], 2)
            self.assertTrue(all(item["isAvailable"] for item in body["items"]))
        with self.backend_db.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM reservations")), 0)
        with self.reservation_db.connect() as connection:
            released_at = connection.scalar(text(
                "SELECT released_at FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": int(reservation.json()["id"])})
            self.assertIsNotNone(released_at)

    def test_equipment_filters_sorting_and_counts_preserve_the_browse_contract(self):
        features = ["tripod", "sd_card"]
        booked = self.resource("SCRUM-72 Camera A", "EQUIPMENT", features=features)
        free = self.resource("SCRUM-72 Camera B", "EQUIPMENT", features=features)
        self.resource("SCRUM-72 Basic camera", "EQUIPMENT", features=["tripod"])
        laptop = self.resource("SCRUM-72 Laptop", "EQUIPMENT", equipmentType="laptop",
                               features=features)
        self.resource("SCRUM-72 Maintenance camera", "EQUIPMENT", status="MAINTENANCE",
                      features=features)
        reservation = self.book(self.body(booked))
        self.assertEqual(reservation.status_code, 201, reservation.text)

        params = {
            "features": "tripod,sd_card,tripod", "equipmentType": "camera",
            "availableOnly": "false", "pageSize": 1,
        }
        first = self.assert_catalog(self.catalog(CATALOG_PATHS[1], **params))
        second = self.assert_catalog(self.catalog(CATALOG_PATHS[1], **params, page=2))
        self.assertEqual(first["pagination"], {
            "page": 1, "pageSize": 1, "totalItems": 2, "totalPages": 2,
        })
        self.assertEqual(first["filters"]["features"], features)
        self.assertEqual(first["items"][0]["id"], free["id"])
        self.assertTrue(first["items"][0]["isAvailable"])
        self.assertEqual(second["items"][0]["id"], booked["id"])
        self.assertFalse(second["items"][0]["isAvailable"])
        for body in (first, second):
            self.assertEqual(body["items"][0]["status"], "ACTIVE")
            self.assertEqual(body["items"][0]["equipmentType"], "camera")
            self.assertIsNone(body["items"][0]["capacity"])
        empty = self.assert_catalog(self.catalog(CATALOG_PATHS[1], equipmentType="camera",
                                                minCapacity=1))
        self.assertEqual(empty["pagination"]["totalItems"], 0)
        # The legacy API has no equipmentType filter, so the matching laptop remains.
        legacy = self.assert_catalog(self.catalog(CATALOG_PATHS[0], features="tripod,sd_card",
                                                 availableOnly="false"))
        self.assertEqual({item["id"] for item in legacy["items"]}, {
            booked["id"], free["id"], laptop["id"],
        })

    def test_catalog_filtering_and_pagination_span_multiple_availability_batches(self):
        # Bulk availability fixtures need real allocation owners. The old fake
        # offer IDs violate SCRUM-87's offer foreign key. This read-path fixture
        # deliberately bypasses booking policy; API creation/caps are tested elsewhere.
        with self.backend_db.begin() as connection:
            ids = sorted(connection.execute(text(
                "INSERT INTO resources (name, kind, category, capacity, location, features) "
                "SELECT 'Batch room ' || lpad(n::text, 4, '0'), 'ROOM', :category, 4, "
                "'Integration lab', ARRAY['whiteboard']::text[] "
                "FROM generate_series(1, 503) AS n RETURNING id"
            ), {"category": self.category}).scalars())
        with self.reservation_db.begin() as connection:
            connection.execute(text(
                "WITH booked AS ("
                "INSERT INTO reservations (user_id, resource_id, start_time, end_time, checkin_deadline) "
                "SELECT :user_id, resource_id, :start_time, :end_time, :deadline "
                "FROM unnest(CAST(:ids AS bigint[])) AS resource_id "
                "RETURNING id, resource_id, start_time, end_time) "
                "INSERT INTO resource_allocations (reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time FROM booked"
            ), {"user_id": int(self.accounts["student"]["id"]), "ids": ids[:500],
                "start_time": self.start, "end_time": self.end,
                "deadline": self.start + timedelta(minutes=15)})
        # Retain the unique fixtures until the disposable stack is removed.
        for path in CATALOG_PATHS:
            with self.subTest(path=path):
                first = self.assert_catalog(self.catalog(path, pageSize=2))
                second = self.assert_catalog(self.catalog(path, pageSize=2, page=2))
                self.assertEqual([item["id"] for item in first["items"]], [
                    str(resource_id) for resource_id in ids[500:502]
                ])
                self.assertEqual(first["pagination"], {
                    "page": 1, "pageSize": 2, "totalItems": 3, "totalPages": 2,
                })
                self.assertEqual([item["id"] for item in second["items"]], [str(ids[502])])

    def test_batch_endpoint_verifies_both_roles_and_returns_no_booking_details(self):
        resource = self.resource("SCRUM-72 Batch booked")
        free = self.resource("SCRUM-72 Batch free")
        reservation = self.book(self.body(resource))
        self.assertEqual(reservation.status_code, 201, reservation.text)
        for account in ("student", "admin"):
            response = self.reservation.post(
                "/api/v1/reservations/availability", headers=self.accounts[account]["headers"],
                json={
                    "resourceIds": [int(free["id"]), int(resource["id"]), int(free["id"])],
                    "startTime": self.start.isoformat(), "endTime": self.end.isoformat(),
                },
            )
            body = self.assert_catalog(response)
            self.assertEqual(body, {
                "startTime": self.start.isoformat().replace("+00:00", "Z"),
                "endTime": self.end.isoformat().replace("+00:00", "Z"),
                "items": [
                    {"resourceId": free["id"], "isAvailable": True},
                    {"resourceId": resource["id"], "isAvailable": False},
                ],
            })

    def test_invalid_tokens_and_windows_are_rejected_through_real_http(self):
        resource = self.resource("SCRUM-72 Authentication")
        for headers in ({}, {"Authorization": "Bearer not-a-valid-jwt"}):
            for path in CATALOG_PATHS:
                response = self.backend.get(path, headers=headers)
                self.assertEqual(response.status_code, 401, response.text)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
            response = self.reservation.post(
                "/api/v1/reservations/availability", headers=headers,
                json={"resourceIds": [int(resource["id"])],
                      "startTime": self.start.isoformat(), "endTime": self.end.isoformat()},
            )
            self.assertEqual(response.status_code, 401, response.text)
        for path in CATALOG_PATHS:
            response = self.backend.get(path, headers=self.accounts["student"]["headers"],
                                        params={"startTime": self.start.isoformat()})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        invalid = self.reservation.post(
            "/api/v1/reservations/availability", headers=self.accounts["student"]["headers"],
            json={"resourceIds": [int(resource["id"])] * 501,
                  "startTime": self.start.isoformat(), "endTime": self.end.isoformat()},
        )
        self.assertEqual(invalid.status_code, 422, invalid.text)

    def test_unreachable_reservation_fails_both_catalogs_without_false_availability(self):
        self.resource("SCRUM-72 Outage")
        for path in CATALOG_PATHS:
            for available_only in ("true", "false"):
                response = self.catalog(path, client=self.catalog_unavailable,
                                        availableOnly=available_only)
                self.assertEqual(response.status_code, 503, response.text)
                self.assertEqual(response.json()["detail"]["code"], "AVAILABILITY_CHECK_UNAVAILABLE")
                self.assertTrue(response.json()["detail"]["retryable"])
                self.assertEqual(response.headers["Retry-After"], "5")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertNotIn("items", response.json())
            no_time = self.catalog_unavailable.get(
                path, headers=self.accounts["student"]["headers"],
                params={"category": self.category},
            )
            body = self.assert_catalog(no_time)
            self.assertIsNone(body["items"][0]["isAvailable"])
            empty = self.assert_catalog(self.catalog(path, client=self.catalog_unavailable,
                                                    minCapacity=99))
            self.assertEqual(empty["items"], [])
            self.assertEqual(empty["pagination"]["totalItems"], 0)

    def test_unreachable_account_backend_fails_direct_availability(self):
        resource = self.resource("SCRUM-72 Account outage")
        response = self.unavailable.post(
            "/api/v1/reservations/availability", headers=self.accounts["student"]["headers"],
            json={"resourceIds": [int(resource["id"])],
                  "startTime": self.start.isoformat(), "endTime": self.end.isoformat()},
        )
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()["detail"]["code"], "ACCOUNT_CHECK_UNAVAILABLE")
        self.assertTrue(response.json()["detail"]["retryable"])
        self.assertEqual(response.headers["Retry-After"], "5")
