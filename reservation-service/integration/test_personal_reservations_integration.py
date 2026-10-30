"""Cancellation and rebooking through the actual service APIs."""

from datetime import datetime

from sqlalchemy import text

import test_backend_integration as backend_integration


class LivePersonalReservationsTests(backend_integration.LiveServiceTestCase):
    def test_another_student_rebooks_cancelled_slot_without_changing_history(self):
        resource = self.create_resource(name="SCRUM-64 cancellation and rebooking")
        body = self.booking_body(resource)
        original = self.book(body)
        self.assertEqual(original.status_code, 201, original.text)
        original_id = original.json()["id"]

        def assert_availability(expected):
            response = self.reservation.post(
                "/api/v1/reservations/availability",
                headers=self.accounts["other"]["headers"],
                json={
                    "resourceIds": [int(resource["id"])],
                    "startTime": body["startTime"], "endTime": body["endTime"],
                },
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["items"], [
                {"resourceId": resource["id"], "isAvailable": expected},
            ])

        def original_records():
            with self.reservation_db.connect() as connection:
                reservation = connection.execute(text(
                    "SELECT * FROM reservations WHERE id = :id"
                ), {"id": int(original_id)}).mappings().one()
                allocation = connection.execute(text(
                    "SELECT * FROM resource_allocations WHERE reservation_id = :id"
                ), {"id": int(original_id)}).mappings().one()
                return dict(reservation), dict(allocation)

        assert_availability(False)
        conflict = self.book(body, "other")
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["detail"]["code"], "RESERVATION_CONFLICT")

        cancellation = self.reservation.post(
            f"/api/v1/reservations/{original_id}/cancel",
            headers=self.accounts["student"]["headers"],
        )
        self.assertEqual(cancellation.status_code, 200, cancellation.text)
        saved_reservation, saved_allocation = original_records()
        self.assertEqual(saved_reservation["status"], "CANCELLED")
        self.assertEqual(
            saved_reservation["cancelled_at"],
            datetime.fromisoformat(cancellation.json()["cancelledAt"]),
        )
        self.assertEqual(
            saved_reservation["released_at"],
            datetime.fromisoformat(cancellation.json()["releasedAt"]),
        )
        self.assertEqual(saved_allocation["released_at"], saved_reservation["released_at"])
        assert_availability(True)

        replacement = self.book(body, "other")
        self.assertEqual(replacement.status_code, 201, replacement.text)
        replacement_body = replacement.json()
        self.assertNotEqual(replacement_body["id"], original_id)
        self.assertEqual(replacement_body["userId"], self.accounts["other"]["id"])
        self.assertEqual(replacement_body["status"], "CONFIRMED")
        self.assertEqual(replacement_body["resourceId"], resource["id"])
        for field in ("startTime", "endTime"):
            self.assertEqual(
                datetime.fromisoformat(replacement_body[field]),
                datetime.fromisoformat(body[field]),
            )
        assert_availability(False)

        self.assertEqual(original_records(), (saved_reservation, saved_allocation))
        history = self.history()
        self.assertEqual(history.status_code, 200, history.text)
        items = {item["id"]: item for item in history.json()["items"]}
        self.assertIn(original_id, items)
        self.assertEqual(items[original_id]["status"], "CANCELLED")
        self.assertNotIn(replacement_body["id"], items)
