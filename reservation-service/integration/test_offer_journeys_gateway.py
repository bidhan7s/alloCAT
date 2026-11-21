"""SCRUM-97: real offer creation, notification, actions and expiry through Nginx.

Accounts/resources use guarded fixture helpers. All journey requests use the
public gateway; the real scheduled worker creates, notifies and expires offers.
No offer rows, clocks or HTTP responses are fabricated. Use compose.scrum97.yml
to enable claims and a one-minute lifetime in the disposable test stack.
"""

import os
import time
import unittest
from datetime import datetime

import httpx
from sqlalchemy import text

from test_backend_integration import LiveServiceTestCase


class LiveOfferJourneyGatewayTests(LiveServiceTestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("LIVE_OFFER_JOURNEYS_ENABLED") != "true":
            raise unittest.SkipTest("Use compose.scrum97.yml for claims and bounded real expiry")
        super().setUpClass()
        origin = os.getenv("LIVE_FRONTEND_API_URL")
        if not origin:
            raise unittest.SkipTest("Requires the isolated frontend gateway")
        cls.gateway = httpx.Client(base_url=origin, timeout=10)
        cls.addClassCleanup(cls.gateway.close)

    def login(self, account):
        response = self.gateway.post("/api/v1/auth/login", json={
            "email": account["email"], "password": account["password"],
        })
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['accessToken']}"}

    def wait_for(self, path, headers, ready, *, timeout=90):
        deadline = time.monotonic() + timeout
        while True:
            response = self.gateway.get(path, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            if ready(payload):
                return payload
            if time.monotonic() >= deadline:
                self.fail(f"Worker result did not appear at {path}: {payload}")
            time.sleep(0.5)

    def released_slot(self, recipients):
        holder = self.login(self.accounts["student"])
        resource = self.create_resource("EQUIPMENT")
        body = self.booking_body(resource)
        booked = self.gateway.post("/api/v1/reservations", headers=holder, json=body)
        self.assertEqual(booked.status_code, 201, booked.text)
        source_id = booked.json()["id"]
        entries = []
        for headers in recipients:
            joined = self.gateway.post("/api/v1/waitlists", headers=headers, json={
                "resourceId": body["resourceId"],
                "desiredStart": body["startTime"], "desiredEnd": body["endTime"],
            })
            self.assertEqual(joined.status_code, 201, joined.text)
            entries.append(joined.json()["id"])
        cancelled = self.gateway.post(
            f"/api/v1/reservations/{source_id}/cancel", headers=holder,
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        return resource, body, source_id, entries

    def ready_offer(self, headers, entry_id, resource_id):
        payload = self.wait_for("/api/v1/reservations/offers", headers, lambda data: any(
            item["waitlistEntryId"] == entry_id for item in data["items"]
        ))
        matches = [item for item in payload["items"] if item["waitlistEntryId"] == entry_id]
        self.assertEqual(len(matches), 1)
        offer_id = matches[0]["offerId"]
        notices = self.wait_for("/api/v1/notifications", headers, lambda data: any(
            item["eventType"] == "OFFER_READY" and item["eventId"] == offer_id
            for item in data["items"]
        ))
        notice = next(item for item in notices["items"]
                      if item["eventType"] == "OFFER_READY" and item["eventId"] == offer_id)
        self.assertEqual(notice["payload"]["offerId"], offer_id)
        self.assertEqual(notice["payload"]["resourceId"], resource_id)
        self.assertIsNone(notice["readAt"])
        details = self.gateway.get(f"/api/v1/reservations/offers/{offer_id}", headers=headers)
        self.assertEqual(details.status_code, 200, details.text)
        self.assertEqual(details.json()["status"], "PENDING")
        self.assertLess(datetime.fromisoformat(details.json()["serverTime"]),
                        datetime.fromisoformat(details.json()["expiresAt"]))
        return offer_id, notice

    def assert_error(self, response, code):
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["detail"]["code"], code)

    def wait_for_resolved_entry(self, headers, entry_id, expected_status):
        # Public lists contain active entries only. Check removal through HTTP,
        # then independently verify the retained terminal history in storage.
        self.wait_for("/api/v1/waitlists", headers, lambda data: all(
            item["id"] != entry_id for item in data["items"]
        ))
        with self.backend_db.connect() as db:
            self.assertEqual(db.scalar(text(
                "SELECT status FROM waitlist_entries WHERE id = :entry"
            ), {"entry": int(entry_id)}), expected_status)

    def assert_notice_unchanged(self, headers, notice):
        listed = self.gateway.get("/api/v1/notifications", headers=headers)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([item for item in listed.json()["items"] if item["id"] == notice["id"]],
                         [notice])
        self.assertTrue(listed.json()["hasUnread"])
        with self.reservation_db.connect() as db:
            self.assertEqual(db.scalar(text(
                "SELECT count(*) FROM notifications WHERE event_type = 'OFFER_READY' "
                "AND event_id = :offer"
            ), {"offer": int(notice["eventId"])}), 1)

    def assert_claim_storage(self, offer_id, reservation_id, resource_id):
        with self.reservation_db.connect() as db:
            self.assertEqual(db.scalar(text(
                "SELECT count(*) FROM reservations WHERE offer_id = :offer"
            ), {"offer": int(offer_id)}), 1)
            allocation = db.execute(text(
                "SELECT reservation_id, offer_id FROM resource_allocations "
                "WHERE resource_id = :resource AND released_at IS NULL"
            ), {"resource": int(resource_id)}).one()
            self.assertEqual(allocation.reservation_id, int(reservation_id))
            self.assertIsNone(allocation.offer_id)
        with self.backend_db.connect() as db:
            self.assertEqual(db.scalar(text(
                "SELECT count(*) FROM reservations WHERE resource_id = :resource"
            ), {"resource": int(resource_id)}), 0)

    def test_acceptance_replays_one_booking_and_preserves_offer_notification(self):
        recipient = self.login(self.accounts["other"])
        outsider = self.login(self.accounts["admin"])
        resource, _, _, entries = self.released_slot([recipient])
        offer_id, notice = self.ready_offer(recipient, entries[0], resource["id"])
        path = f"/api/v1/reservations/offers/{offer_id}"
        for action in ("", "/claim", "/decline"):
            denied = (self.gateway.post(path + action, headers=outsider) if action
                      else self.gateway.get(path, headers=outsider))
            self.assertEqual(denied.status_code, 404, denied.text)
            self.assertEqual(denied.json()["detail"]["code"], "OFFER_NOT_FOUND")
        accepted = self.gateway.post(path + "/claim", headers=recipient)
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["userId"], self.accounts["other"]["id"])
        self.assertEqual(accepted.json()["resourceId"], resource["id"])
        self.assertEqual(accepted.json()["status"], "CONFIRMED")
        replay = self.gateway.post(path + "/claim", headers=recipient)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json(), accepted.json())
        self.assert_error(self.gateway.post(path + "/decline", headers=recipient),
                          "OFFER_NOT_DECLINABLE")
        self.wait_for_resolved_entry(recipient, entries[0], "CLAIMED")
        details = self.gateway.get(path, headers=recipient)
        self.assertEqual(details.status_code, 200, details.text)
        self.assertEqual(details.json()["status"], "CLAIMED")
        history = self.gateway.get("/api/v1/reservations", headers=recipient)
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual([item["id"] for item in history.json()["items"]], [accepted.json()["id"]])
        self.assert_claim_storage(offer_id, accepted.json()["id"], resource["id"])
        self.assert_notice_unchanged(recipient, notice)

    def test_decline_replays_and_hands_the_slot_to_the_next_student(self):
        first = self.login(self.accounts["other"])
        next_account = self.new_account()
        second = self.login(next_account)
        resource, _, _, entries = self.released_slot([first, second])
        offer_id, notice = self.ready_offer(first, entries[0], resource["id"])
        path = f"/api/v1/reservations/offers/{offer_id}"
        declined = self.gateway.post(path + "/decline", headers=first)
        self.assertEqual(declined.status_code, 200, declined.text)
        self.assertEqual(declined.json()["status"], "DECLINED")
        replay = self.gateway.post(path + "/decline", headers=first)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json(), declined.json())
        self.assert_error(self.gateway.post(path + "/claim", headers=first), "OFFER_NOT_CLAIMABLE")
        replacement_id, _ = self.ready_offer(second, entries[1], resource["id"])
        self.assertNotEqual(replacement_id, offer_id)
        self.wait_for_resolved_entry(first, entries[0], "CANCELLED")
        accepted = self.gateway.post(
            f"/api/v1/reservations/offers/{replacement_id}/claim", headers=second,
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["userId"], next_account["id"])
        # An old decline retry must not release the next student's booking.
        self.assertEqual(self.gateway.post(path + "/decline", headers=first).json(), declined.json())
        self.assert_claim_storage(replacement_id, accepted.json()["id"], resource["id"])
        self.assert_notice_unchanged(first, notice)
        history = self.gateway.get("/api/v1/reservations", headers=first)
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["items"], [])

    def test_expired_offer_remains_viewable_but_cannot_create_a_booking(self):
        recipient = self.login(self.accounts["other"])
        resource, body, source_id, entries = self.released_slot([recipient])
        offer_id, notice = self.ready_offer(recipient, entries[0], resource["id"])
        path = f"/api/v1/reservations/offers/{offer_id}"
        expired = self.wait_for(path, recipient, lambda data: data["status"] == "EXPIRED", timeout=120)
        self.assertGreaterEqual(datetime.fromisoformat(expired["serverTime"]),
                                datetime.fromisoformat(expired["expiresAt"]))
        self.assert_error(self.gateway.post(path + "/claim", headers=recipient), "OFFER_NOT_CLAIMABLE")
        self.assert_error(self.gateway.post(path + "/decline", headers=recipient), "OFFER_NOT_DECLINABLE")
        pending = self.gateway.get("/api/v1/reservations/offers", headers=recipient)
        self.assertEqual(pending.status_code, 200, pending.text)
        self.assertEqual(pending.json()["items"], [])
        history = self.gateway.get("/api/v1/reservations", headers=recipient)
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["items"], [])
        self.assert_notice_unchanged(recipient, notice)
        self.wait_for_resolved_entry(recipient, entries[0], "OFFER_EXPIRED")
        self.wait_for_queue_release(source_id)
        replacement = self.gateway.post(
            "/api/v1/reservations", headers=self.login(self.accounts["student"]), json=body,
        )
        self.assertEqual(replacement.status_code, 201, replacement.text)
