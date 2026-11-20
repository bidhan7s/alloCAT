"""Owned offer lookup through real login, Reservation, and the frontend gateway."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from sqlalchemy import text

import test_backend_integration as backend_integration


class LiveOfferDetailsTests(backend_integration.LiveServiceTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        gateway = os.getenv("LIVE_FRONTEND_API_URL")
        if not gateway:
            raise unittest.SkipTest("Requires the isolated frontend gateway")
        cls.frontend = httpx.Client(base_url=gateway, timeout=10)
        cls.addClassCleanup(cls.frontend.close)

    def seed_offer(self, owner, resource):
        # Seed only guarded test storage. The lookup and account verification
        # below use real HTTP; no route, authentication, or response is mocked.
        now = datetime.now(UTC).replace(microsecond=0)
        values = {
            "owner": int(owner["id"]), "resource": int(resource["id"]),
            "now": now, "start": now + timedelta(days=1),
            "end": now + timedelta(days=1, hours=1),
            "expires": now + timedelta(hours=1), "operation": uuid4(),
        }
        with self.reservation_db.begin() as db:
            values["source"] = db.scalar(text(
                "INSERT INTO reservations (user_id, resource_id, start_time, end_time, "
                "status, cancelled_at, released_at) VALUES "
                "(:owner, :resource, :start, :end, 'CANCELLED', :now, :now) RETURNING id"
            ), values)
            values["processing"] = db.scalar(text(
                "INSERT INTO queue_processing_operations (source_reservation_id, release_reason, "
                "resource_id, queue_start, queue_end, protected_start, protected_end, status, finished_at) "
                "VALUES (:source, 'CANCELLATION', :resource, :start, :end, :start, :end, "
                "'COMPLETED', :now) RETURNING id"
            ), values)
            # A fictional entry ID, unique within this isolated fixture.
            values["entry"] = values["source"]
            db.execute(text(
                "INSERT INTO queue_selection_attempts (operation_id, queue_processing_id, "
                "attempt_number, status, selected_entry_id, selected_user_id, finished_at) "
                "VALUES (:operation, :processing, 1, 'ACKNOWLEDGED', :entry, :owner, :now)"
            ), values)
            values["offer"] = db.scalar(text(
                "INSERT INTO offers (selection_operation_id, waitlist_entry_id, user_id, resource_id, "
                "queue_start, queue_end, start_time, end_time, status, created_at, acknowledged_at, "
                "ready_at, expires_at) VALUES (:operation, :entry, :owner, :resource, :start, :end, "
                ":start, :end, 'PENDING', :now, :now, :now, :expires) RETURNING id"
            ), values)
            db.execute(text(
                "INSERT INTO resource_allocations (offer_id, resource_id, start_time, end_time) "
                "VALUES (:offer, :resource, :start, :end)"
            ), values)
        return values

    def test_owned_offer_details_for_both_roles_through_gateway_and_service(self):
        for account in ("student", "admin"):
            with self.subTest(account=account):
                resource = self.create_resource()
                owner = self.accounts[account]
                fixture = self.seed_offer(owner, resource)
                path = f"/api/v1/reservations/offers/{fixture['offer']}"
                with self.reservation_db.connect() as db:
                    before = db.execute(text(
                        "SELECT o.status, o.closed_at, a.released_at FROM offers o "
                        "JOIN resource_allocations a ON a.offer_id = o.id WHERE o.id = :offer"
                    ), fixture).one()
                for client in (self.reservation, self.frontend):
                    response = client.get(path, headers=owner["headers"], params={"userId": "0"})
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    body = response.json()
                    self.assertEqual(body["id"], str(fixture["offer"]))
                    self.assertEqual(body["resourceId"], resource["id"])
                    self.assertEqual(body["status"], "PENDING")
                    self.assertIsNone(body["leaveRequestedAt"])
                    self.assertEqual(datetime.fromisoformat(body["startTime"]), fixture["start"])
                    self.assertLess(datetime.fromisoformat(body["readyAt"]),
                                    datetime.fromisoformat(body["expiresAt"]))
                    self.assertIsNotNone(datetime.fromisoformat(body["serverTime"]).tzinfo)
                    foreign = client.get(path, headers=self.accounts["other"]["headers"],
                                         params={"userId": owner["id"]})
                    missing = client.get("/api/v1/reservations/offers/9223372036854775807",
                                         headers=owner["headers"])
                    self.assertEqual(foreign.status_code, 404, foreign.text)
                    self.assertEqual(missing.status_code, 404, missing.text)
                    self.assertEqual(foreign.json(), missing.json())
                    self.assertEqual(client.get(path).status_code, 401)
                with self.reservation_db.connect() as db:
                    after = db.execute(text(
                        "SELECT o.status, o.closed_at, a.released_at FROM offers o "
                        "JOIN resource_allocations a ON a.offer_id = o.id WHERE o.id = :offer"
                    ), fixture).one()
                self.assertEqual(after, before)
