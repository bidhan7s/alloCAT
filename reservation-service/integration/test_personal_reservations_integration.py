"""Cancellation and rebooking through the actual service APIs."""

from datetime import datetime

from sqlalchemy import text

import test_backend_integration as backend_integration


class LivePersonalReservationsTests(backend_integration.LiveServiceTestCase):
    def records(self, reservation_id):
        with self.reservation_db.connect() as connection:
            reservation = connection.execute(text(
                # Compare booking state, not asynchronously updated worker metadata.
                "SELECT id, user_id, resource_id, start_time, end_time, status, "
                "checkin_deadline, offer_id, cancelled_at, no_show_at, released_at, "
                "completed_at, created_at FROM reservations WHERE id = :id"
            ), {"id": int(reservation_id)}).mappings().one()
            allocation = connection.execute(text(
                "SELECT * FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": int(reservation_id)}).mappings().one()
            return dict(reservation), dict(allocation)

    def cancel(self, reservation_id, account="admin", **kwargs):
        return self.reservation.post(
            f"/api/v1/reservations/{reservation_id}/cancel",
            headers=self.accounts[account]["headers"], **kwargs,
        )

    def test_administrator_books_views_and_cancels_only_own_room_and_equipment(self):
        for kind in ("ROOM", "EQUIPMENT"):
            with self.subTest(kind=kind):
                resource = self.create_resource(kind, name=f"SCRUM-94 {kind}")
                body = self.booking_body(resource)
                admin = self.book(body, "admin")
                student = self.book(self.booking_body(resource, offset=2))
                self.assertEqual(admin.status_code, 201, admin.text)
                self.assertEqual(student.status_code, 201, student.text)
                admin_id, student_id = admin.json()["id"], student.json()["id"]
                self.assertEqual(admin.json()["userId"], self.accounts["admin"]["id"])
                before_admin, before_student = self.records(admin_id), self.records(student_id)

                # Even an administrator cannot choose a different history owner.
                history = self.reservation.get(
                    "/api/v1/reservations",
                    headers=self.accounts["admin"]["headers"],
                    params={"userId": self.accounts["student"]["id"]},
                )
                self.assertEqual(history.status_code, 200, history.text)
                items = {item["id"]: item for item in history.json()["items"]}
                self.assertIn(admin_id, items)
                self.assertNotIn(student_id, items)
                self.assertEqual(items[admin_id]["status"], "CONFIRMED")
                student_history = self.history()
                self.assertEqual(student_history.status_code, 200, student_history.text)
                self.assertNotIn(admin_id, {item["id"] for item in student_history.json()["items"]})

                for reservation_id, account in ((student_id, "admin"), (admin_id, "student")):
                    denied = self.cancel(reservation_id, account)
                    self.assertEqual(denied.status_code, 404, denied.text)
                    self.assertEqual(denied.json()["detail"]["code"], "RESERVATION_NOT_FOUND")
                    self.assertEqual(self.records(admin_id), before_admin)
                    self.assertEqual(self.records(student_id), before_student)

                cancelled = self.cancel(admin_id)
                self.assertEqual(cancelled.status_code, 200, cancelled.text)
                saved, allocation = self.records(admin_id)
                self.assertEqual(saved["status"], "CANCELLED")
                self.assertEqual(saved["cancelled_at"], datetime.fromisoformat(cancelled.json()["cancelledAt"]))
                self.assertEqual(saved["released_at"], saved["cancelled_at"])
                self.assertEqual(allocation["released_at"], saved["cancelled_at"])
                self.assertEqual(self.records(student_id), before_student)

                repeated = self.cancel(admin_id)
                self.assertEqual(repeated.status_code, 409, repeated.text)
                self.assertEqual(repeated.json()["detail"]["code"], "RESERVATION_NOT_CANCELLABLE")
                self.assertEqual(self.records(admin_id), (saved, allocation))
                refreshed = self.history("admin")
                self.assertEqual(refreshed.status_code, 200, refreshed.text)
                items = {item["id"]: item for item in refreshed.json()["items"]}
                self.assertEqual(items[admin_id]["status"], "CANCELLED")
                self.assertNotIn(student_id, items)
                # Rebooking proves that cancellation released the allocation.
                self.wait_for_queue_release(admin_id)
                replacement = self.book(body, "other")
                self.assertEqual(replacement.status_code, 201, replacement.text)
                self.assertEqual(self.records(admin_id), (saved, allocation))

    def test_administrator_cannot_cancel_started_booking_with_forged_client_time(self):
        resource = self.create_resource("EQUIPMENT", name="SCRUM-94 started booking")
        booking = self.book(self.booking_body(resource), "admin")
        self.assertEqual(booking.status_code, 201, booking.text)
        reservation_id = booking.json()["id"]
        # Move only this test fixture. Recreate its allocation to preserve the
        # immediate composite foreign key while changing the reserved interval.
        with self.reservation_db.begin() as connection:
            connection.execute(text(
                "DELETE FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": int(reservation_id)})
            connection.execute(text(
                "UPDATE reservations SET start_time = now() - interval '1 minute', "
                "end_time = now() + interval '59 minutes' WHERE id = :id"
            ), {"id": int(reservation_id)})
            connection.execute(text(
                "INSERT INTO resource_allocations (reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time FROM reservations WHERE id = :id"
            ), {"id": int(reservation_id)})
        before = self.records(reservation_id)

        response = self.cancel(reservation_id, json={"cancelledAt": "1900-01-01T00:00:00Z"})

        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["detail"]["code"], "RESERVATION_ALREADY_STARTED")
        self.assertEqual(self.records(reservation_id), before)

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
                    "SELECT id, user_id, resource_id, start_time, end_time, status, "
                    "checkin_deadline, offer_id, cancelled_at, no_show_at, released_at, "
                    "completed_at, created_at FROM reservations WHERE id = :id"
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
        self.wait_for_queue_release(original_id)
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
