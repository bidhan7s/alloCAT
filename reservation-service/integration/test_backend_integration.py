"""Real HTTP and database checks for the isolated compose.integration.yml stack.

SQL below only changes test fixtures and inspects results; application requests
must obtain account and resource information through the backend APIs.
"""

import os
import time
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


class LiveServiceTestCase(unittest.TestCase):
    """Shared real-service connections and fictional fixture account helpers."""

    @classmethod
    def setUpClass(cls):
        keys = (
            "LIVE_BACKEND_API_URL", "LIVE_RESERVATION_API_URL",
            "LIVE_UNAVAILABLE_API_URL", "LIVE_BACKEND_DATABASE_URL",
            "LIVE_RESERVATION_DATABASE_URL",
        )
        if not all(os.getenv(key) for key in keys):
            raise unittest.SkipTest("Run using compose.integration.yml")

        # This suite deliberately changes fixtures: refuse non-test databases.
        for key, expected in (
            ("LIVE_BACKEND_DATABASE_URL", "backend_integration"),
            ("LIVE_RESERVATION_DATABASE_URL", "reservations_integration"),
        ):
            if make_url(os.environ[key]).database != expected:
                raise RuntimeError(f"{key} must point to the isolated integration database")

        cls.backend = httpx.Client(base_url=os.environ[keys[0]], timeout=5)
        cls.reservation = httpx.Client(base_url=os.environ[keys[1]], timeout=5)
        cls.unavailable = httpx.Client(base_url=os.environ[keys[2]], timeout=5)
        for client in (cls.backend, cls.reservation, cls.unavailable):
            cls.addClassCleanup(client.close)
        cls.backend_db = create_engine(os.environ[keys[3]])
        cls.reservation_db = create_engine(os.environ[keys[4]])
        cls.addClassCleanup(cls.backend_db.dispose)
        cls.addClassCleanup(cls.reservation_db.dispose)

    def setUp(self):
        self._create_fixture_accounts()

    def _create_fixture_accounts(self):
        # Keep prior bookings and their durable queue references intact. Each
        # scenario gets fresh capacity; the disposable databases own cleanup.
        self.accounts = {
            name: self.new_account("administrator" if name == "admin" else "student")
            for name in ("student", "other", "admin")
        }

    def new_account(self, role="student"):
        email = f"live-booking-{uuid4().hex}@example.com"
        password = "Isolated live booking password!"
        registered = self.backend.post("/api/v1/auth/register", json={
            "name": "Live booking test", "email": email, "password": password,
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        account_id = registered.json()["id"]
        self.assertEqual(registered.json()["role"], "student")
        if role == "administrator":
            # Provision only this fictional account in the guarded test DB.
            with self.backend_db.begin() as connection:
                connection.execute(text("UPDATE users SET role = 'administrator' WHERE id = :id"),
                                   {"id": int(account_id)})
        login = self.backend.post("/api/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(login.status_code, 200, login.text)
        headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
        identity = self.backend.get("/api/v1/users/me", headers=headers)
        self.assertEqual(identity.status_code, 200, identity.text)
        self.assertEqual(identity.json()["id"], account_id)
        self.assertEqual(identity.json()["role"], role)
        return {"id": account_id, "headers": headers, "email": email, "password": password}

    def wait_for_queue_release(self, reservation_id):
        # Cancellation/no-show first protects the slot for Waitlist processing.
        # Our unique resource has no queue entries: only QUEUE_EXHAUSTED proves
        # that the worker contacted Waitlist and released its protected hold.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            with self.reservation_db.connect() as connection:
                operation = connection.execute(text(
                    "SELECT q.status, q.close_reason, a.released_at "
                    "FROM queue_processing_operations q "
                    "JOIN resource_allocations a ON a.queue_operation_id = q.id "
                    "WHERE q.source_reservation_id = :id"
                ), {"id": int(reservation_id)}).mappings().one_or_none()
            if operation is not None and operation["status"] == "CLOSED":
                self.assertEqual(operation["close_reason"], "QUEUE_EXHAUSTED", dict(operation))
                self.assertIsNotNone(operation["released_at"])
                return
            time.sleep(0.1)
        self.fail(f"Queue processing did not release reservation {reservation_id}: {operation}")

    def create_resource(self, kind="ROOM", **changes):
        body = {
            "name": f"SCRUM-71 {kind} {uuid4().hex[:12]}",
            "kind": kind, "category": "scrum71-test", "location": "Integration lab",
        }
        body.update({"capacity": 4} if kind == "ROOM" else {"equipmentType": "camera"})
        body.update(changes)
        response = self.backend.post(
            "/api/v1/resources", headers=self.accounts["admin"]["headers"], json=body,
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def booking_body(self, resource, offset=0):
        start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1, hours=offset)
        return {
            "resourceId": int(resource["id"]),
            "startTime": start.isoformat(),
            "endTime": (start + timedelta(hours=1)).isoformat(),
        }

    def book(self, body, account="student", client=None):
        return (client or self.reservation).post(
            "/api/v1/reservations", headers=self.accounts[account]["headers"], json=body,
        )

    def history(self, account="student", client=None):
        return (client or self.reservation).get(
            "/api/v1/reservations", headers=self.accounts[account]["headers"],
        )


class LiveBackendIntegrationTests(LiveServiceTestCase):
    def test_owned_student_room_first_checkin_commits_qr_and_retains_allocation(self):
        room = self.create_resource()
        booking = self.book(self.booking_body(room))
        self.assertEqual(booking.status_code, 201, booking.text)
        reservation_id = int(booking.json()["id"])

        # Move only this isolated fixture into a generous live window. Recreate
        # its allocation in the same transaction to respect the immediate
        # composite foreign key; all production constraints remain enabled.
        with self.reservation_db.begin() as connection:
            connection.execute(text(
                "DELETE FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id})
            window = connection.execute(text(
                "UPDATE reservations SET start_time = now() - interval '1 minute', "
                "end_time = now() + interval '59 minutes', "
                "checkin_deadline = now() + interval '14 minutes' "
                "WHERE id = :id RETURNING start_time, checkin_deadline"
            ), {"id": reservation_id}).one()
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id})
            before_allocation = dict(connection.execute(text(
                "SELECT * FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id}).mappings().one())
            self.assertIsNone(before_allocation["released_at"])
            self.assertEqual(connection.scalar(text(
                "SELECT count(*) FROM check_ins WHERE reservation_id = :id"
            ), {"id": reservation_id}), 0)

        response = self.reservation.post(
            f"/api/v1/reservations/{reservation_id}/check-in",
            headers=self.accounts["student"]["headers"],
            json={"qrPayload": f"room:{room['id']}"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        payload = response.json()
        self.assertEqual(set(payload), {"id", "status", "checkedInAt"})
        self.assertEqual(payload["id"], str(reservation_id))
        self.assertEqual(payload["status"], "ACTIVE")
        self.assertTrue(payload["checkedInAt"].endswith("Z"))
        checked_in_at = datetime.fromisoformat(payload["checkedInAt"])
        self.assertLessEqual(window.start_time, checked_in_at)
        self.assertLess(checked_in_at, window.checkin_deadline)

        # A separate connection observes committed state after HTTP success.
        with self.reservation_db.connect() as connection:
            check_ins = connection.execute(text(
                "SELECT checked_in_at, method FROM check_ins WHERE reservation_id = :id"
            ), {"id": reservation_id}).all()
            self.assertEqual(check_ins, [(checked_in_at, "QR")])
            reservation = connection.execute(text(
                "SELECT user_id, status, start_time, checkin_deadline, "
                "released_at, no_show_at FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            self.assertEqual(str(reservation.user_id), self.accounts["student"]["id"])
            self.assertEqual(reservation.status, "ACTIVE")
            self.assertEqual(reservation.start_time, window.start_time)
            self.assertEqual(reservation.checkin_deadline, window.checkin_deadline)
            self.assertIsNone(reservation.released_at)
            self.assertIsNone(reservation.no_show_at)
            after_allocation = dict(connection.execute(text(
                "SELECT * FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id}).mappings().one())
            self.assertEqual(after_allocation, before_allocation)

    def test_owned_student_room_late_repeat_preserves_all_records(self):
        room = self.create_resource()
        booking = self.book(self.booking_body(room))
        self.assertEqual(booking.status_code, 201, booking.text)
        reservation_id = int(booking.json()["id"])
        with self.reservation_db.begin() as connection:
            connection.execute(text(
                "DELETE FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "UPDATE reservations SET start_time = now() - interval '1 minute', "
                "end_time = now() + interval '59 minutes', "
                "checkin_deadline = now() + interval '14 minutes' WHERE id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        url = f"/api/v1/reservations/{reservation_id}/check-in"
        headers = self.accounts["student"]["headers"]
        body = {"qrPayload": f"room:{room['id']}"}
        first = self.reservation.post(url, headers=headers, json=body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.headers["Cache-Control"], "no-store")
        original_timestamp = datetime.fromisoformat(first.json()["checkedInAt"])
        self.assertEqual(first.json(), {
            "id": str(reservation_id), "status": "ACTIVE",
            "checkedInAt": original_timestamp.isoformat().replace("+00:00", "Z"),
        })

        # Keep the HTTP-created check-in timestamp untouched. The midpoint
        # between that timestamp and this later DB transaction is already past
        # but still after the check-in: no waiting for a boundary is necessary.
        # Move the start with the deadline to retain start + 15 minutes, and
        # recreate the same allocation to satisfy its immediate composite FK.
        with self.reservation_db.begin() as connection:
            allocation = connection.execute(text(
                "DELETE FROM resource_allocations WHERE reservation_id = :id "
                "RETURNING id, created_at"
            ), {"id": reservation_id}).one()
            window = connection.execute(text(
                "UPDATE reservations r SET "
                "checkin_deadline = c.checked_in_at + (now() - c.checked_in_at) / 2, "
                "start_time = c.checked_in_at + (now() - c.checked_in_at) / 2 "
                "- interval '15 minutes' "
                "FROM check_ins c WHERE r.id = :id AND c.reservation_id = r.id "
                "RETURNING r.start_time, r.checkin_deadline, r.end_time, now() AS as_of"
            ), {"id": reservation_id}).one()
            self.assertLessEqual(window.start_time, original_timestamp)
            self.assertLess(original_timestamp, window.checkin_deadline)
            self.assertLess(window.checkin_deadline, window.as_of)
            self.assertLess(window.as_of, window.end_time)
            self.assertEqual(
                window.checkin_deadline - window.start_time, timedelta(minutes=15),
            )
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(id, reservation_id, resource_id, start_time, end_time, created_at) "
                "OVERRIDING SYSTEM VALUE "
                "SELECT :allocation_id, id, resource_id, start_time, end_time, :created_at "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id, "allocation_id": allocation.id,
                "created_at": allocation.created_at})

        def snapshot():
            with self.reservation_db.connect() as connection:
                return tuple(
                    [dict(row) for row in connection.execute(text(query),
                        {"id": reservation_id}).mappings().all()]
                    for query in (
                        "SELECT * FROM reservations WHERE id = :id",
                        "SELECT * FROM resource_allocations WHERE reservation_id = :id",
                        "SELECT * FROM check_ins WHERE reservation_id = :id",
                    )
                )

        before = snapshot()
        self.assertEqual([len(rows) for rows in before], [1, 1, 1])
        self.assertEqual(before[0][0]["status"], "ACTIVE")
        self.assertIsNone(before[0][0]["released_at"])
        self.assertIsNone(before[1][0]["released_at"])
        self.assertEqual(before[2][0]["method"], "QR")
        self.assertEqual(before[2][0]["checked_in_at"], original_timestamp)

        repeat = self.reservation.post(url, headers=headers, json=body)
        self.assertEqual(repeat.status_code, 200, repeat.text)
        self.assertEqual(repeat.headers["Cache-Control"], "no-store")
        self.assertEqual(repeat.json(), first.json())
        self.assertEqual(snapshot(), before)

    def test_other_student_checkin_is_hidden_before_and_after_owner_success(self):
        room = self.create_resource()
        booking = self.book(self.booking_body(room))
        self.assertEqual(booking.status_code, 201, booking.text)
        reservation_id = int(booking.json()["id"])
        self.assertNotEqual(self.accounts["student"]["id"], self.accounts["other"]["id"])

        # Prepare only this isolated fixture; keep the immediate composite FK
        # and deferred allocation constraints enabled throughout the transaction.
        with self.reservation_db.begin() as connection:
            connection.execute(text(
                "DELETE FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "UPDATE reservations SET start_time = now() - interval '1 minute', "
                "end_time = now() + interval '59 minutes', "
                "checkin_deadline = now() + interval '14 minutes' WHERE id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        def snapshot():
            with self.reservation_db.connect() as connection:
                return tuple(
                    [dict(row) for row in connection.execute(text(query),
                        {"id": reservation_id}).mappings().all()]
                    for query in (
                        "SELECT * FROM reservations WHERE id = :id",
                        "SELECT * FROM resource_allocations WHERE reservation_id = :id",
                        "SELECT * FROM check_ins WHERE reservation_id = :id",
                    )
                )

        url = f"/api/v1/reservations/{reservation_id}/check-in"
        body = {"qrPayload": f"room:{room['id']}"}

        def assert_other_student_rejected():
            before = snapshot()
            response = self.reservation.post(
                url, headers=self.accounts["other"]["headers"], json=body,
            )
            self.assertEqual(response.status_code, 404, response.text)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            # Exact generic envelope excludes the owner's timestamp, status,
            # identity, and any other reservation details on both paths.
            self.assertEqual(response.json(), {"detail": {
                "code": "RESERVATION_NOT_FOUND",
                "message": "That reservation could not be found.",
                "fieldErrors": [],
            }})
            self.assertEqual(snapshot(), before)
            return response

        before = snapshot()
        self.assertEqual([len(rows) for rows in before], [1, 1, 0])
        self.assertEqual(before[0][0]["status"], "CONFIRMED")
        self.assertEqual(str(before[0][0]["user_id"]), self.accounts["student"]["id"])
        self.assertIsNone(before[1][0]["released_at"])
        first_rejection = assert_other_student_rejected()

        owner = self.reservation.post(
            url, headers=self.accounts["student"]["headers"], json=body,
        )
        self.assertEqual(owner.status_code, 200, owner.text)
        self.assertEqual(owner.headers["Cache-Control"], "no-store")
        self.assertEqual(set(owner.json()), {"id", "status", "checkedInAt"})
        self.assertEqual(owner.json()["id"], str(reservation_id))
        self.assertEqual(owner.json()["status"], "ACTIVE")
        original_timestamp = datetime.fromisoformat(owner.json()["checkedInAt"])
        after_owner = snapshot()
        self.assertEqual([len(rows) for rows in after_owner], [1, 1, 1])
        self.assertEqual(after_owner[0][0]["status"], "ACTIVE")
        self.assertIsNone(after_owner[0][0]["released_at"])
        self.assertEqual(after_owner[1], before[1])
        self.assertEqual(after_owner[2][0]["checked_in_at"], original_timestamp)
        self.assertEqual(after_owner[2][0]["method"], "QR")

        repeat_rejection = assert_other_student_rejected()
        self.assertEqual(repeat_rejection.json(), first_rejection.json())
        self.assertNotIn(owner.json()["checkedInAt"], repeat_rejection.text)

    def test_inactive_owner_repeat_rejects_previously_issued_token_without_changes(self):
        room = self.create_resource()
        booking = self.book(self.booking_body(room))
        self.assertEqual(booking.status_code, 201, booking.text)
        reservation_id = int(booking.json()["id"])
        account_id = int(self.accounts["student"]["id"])
        headers = self.accounts["student"]["headers"]

        # Only isolated timing fixtures change; production constraints stay on.
        with self.reservation_db.begin() as connection:
            connection.execute(text(
                "DELETE FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "UPDATE reservations SET start_time = now() - interval '1 minute', "
                "end_time = now() + interval '59 minutes', "
                "checkin_deadline = now() + interval '14 minutes' WHERE id = :id"
            ), {"id": reservation_id})
            connection.execute(text(
                "INSERT INTO resource_allocations "
                "(reservation_id, resource_id, start_time, end_time) "
                "SELECT id, resource_id, start_time, end_time "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id})

        url = f"/api/v1/reservations/{reservation_id}/check-in"
        body = {"qrPayload": f"room:{room['id']}"}
        first = self.reservation.post(url, headers=headers, json=body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.headers["Cache-Control"], "no-store")
        original_timestamp = datetime.fromisoformat(first.json()["checkedInAt"])
        self.assertEqual(first.json(), {
            "id": str(reservation_id), "status": "ACTIVE",
            "checkedInAt": original_timestamp.isoformat().replace("+00:00", "Z"),
        })

        def snapshot():
            with self.reservation_db.connect() as connection:
                return tuple(
                    [dict(row) for row in connection.execute(text(query),
                        {"id": reservation_id}).mappings().all()]
                    for query in (
                        "SELECT * FROM reservations WHERE id = :id",
                        "SELECT * FROM resource_allocations WHERE reservation_id = :id",
                        "SELECT * FROM check_ins WHERE reservation_id = :id",
                    )
                )

        before = snapshot()
        self.assertEqual([len(rows) for rows in before], [1, 1, 1])
        self.assertEqual(before[0][0]["status"], "ACTIVE")
        self.assertEqual(before[0][0]["user_id"], account_id)
        self.assertIsNone(before[0][0]["released_at"])
        self.assertIsNone(before[1][0]["released_at"])
        self.assertEqual(before[2][0]["checked_in_at"], original_timestamp)
        self.assertEqual(before[2][0]["method"], "QR")
        with self.backend_db.connect() as connection:
            original_status = connection.execute(text(
                "SELECT status FROM users WHERE id = :id"
            ), {"id": account_id}).scalar_one()
        self.assertEqual(original_status, "ACTIVE")

        try:
            with self.backend_db.begin() as connection:
                connection.execute(text(
                    "UPDATE users SET status = 'SUSPENDED' WHERE id = :id"
                ), {"id": account_id})

            # Reuse the exact token that succeeded before suspension: no login
            # or token replacement can hide stale account verification.
            repeat = self.reservation.post(url, headers=headers, json=body)
            self.assertEqual(repeat.status_code, 401, repeat.text)
            self.assertEqual(repeat.headers["WWW-Authenticate"], "Bearer")
            self.assertEqual(repeat.headers["Cache-Control"], "no-store")
            self.assertEqual(repeat.json(), {"detail": {
                "code": "INVALID_OR_INACTIVE_ACCOUNT",
                "message": "Please sign in again.",
                "fieldErrors": [],
            }})
            self.assertNotIn(first.json()["checkedInAt"], repeat.text)
            self.assertEqual(snapshot(), before)
        finally:
            with self.backend_db.begin() as connection:
                connection.execute(text(
                    "UPDATE users SET status = :status WHERE id = :id"
                ), {"id": account_id, "status": original_status})

        restored = self.backend.get("/api/v1/users/me", headers=headers)
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(restored.json()["id"], str(account_id))

    def test_real_login_booking_history_and_storage_boundaries(self):
        room = self.create_resource()
        equipment = self.create_resource("EQUIPMENT")
        body = self.booking_body(room)
        room_booking = self.book(body)
        equipment_booking = self.book(self.booking_body(equipment))
        admin_booking = self.book(self.booking_body(room, offset=3), "admin")
        for result, account in (
            (room_booking, "student"), (equipment_booking, "student"),
            (admin_booking, "admin"),
        ):
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["userId"], self.accounts[account]["id"])

        conflict = self.book(body, "other")
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["detail"]["code"], "RESERVATION_CONFLICT")
        adjacent_body = {
            **body, "startTime": body["endTime"],
            "endTime": (datetime.fromisoformat(body["endTime"]) + timedelta(hours=1)).isoformat(),
        }
        adjacent = self.book(adjacent_body, "other")
        self.assertEqual(adjacent.status_code, 201, adjacent.text)

        history = self.reservation.get(
            f"/api/v1/reservations?userId={self.accounts['other']['id']}",
            headers=self.accounts["student"]["headers"],
        )
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.headers["Cache-Control"], "no-store")
        items = {item["id"]: item for item in history.json()["items"]}
        self.assertIn(room_booking.json()["id"], items)
        self.assertIn(equipment_booking.json()["id"], items)
        self.assertNotIn(adjacent.json()["id"], items)
        self.assertNotIn(admin_booking.json()["id"], items)
        for booking, resource in ((room_booking, room), (equipment_booking, equipment)):
            self.assertEqual(items[booking.json()["id"]]["resource"], {
                key: resource[key] for key in ("id", "name", "kind", "location")
            })

        with self.reservation_db.connect() as connection:
            for booking, resource in ((room_booking, room), (equipment_booking, equipment)):
                row = connection.execute(text(
                    "SELECT r.user_id, r.checkin_deadline, r.start_time, a.resource_id "
                    "FROM reservations r JOIN resource_allocations a ON a.reservation_id = r.id "
                    "WHERE r.id = :id"
                ), {"id": int(booking.json()["id"])}).one()
                self.assertEqual(str(row.user_id), self.accounts["student"]["id"])
                self.assertEqual(str(row.resource_id), resource["id"])
                self.assertEqual(row.checkin_deadline, (
                    row.start_time + timedelta(minutes=15) if resource["kind"] == "ROOM" else None
                ))
            tables = set(connection.execute(text(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )).scalars())
            self.assertEqual(tables, {
                "reservations", "resource_allocations", "check_ins", "alembic_version",
                "queue_processing_operations", "queue_selection_attempts", "offers", "notifications",
            })
        with self.backend_db.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM reservations")), 0)

    def test_worker_releases_overdue_room_booking(self):
        room = self.create_resource(category=f"scrum79-worker-{uuid4().hex[:12]}")
        body = self.booking_body(room)
        start = datetime.fromisoformat(body["startTime"]).replace(
            minute=datetime.fromisoformat(body["startTime"]).minute // 15 * 15,
            second=0,
            microsecond=0,
        )
        body = {
            **body,
            "startTime": start.isoformat(),
            "endTime": (start + timedelta(hours=1)).isoformat(),
        }
        booking = self.book(body)
        self.assertEqual(booking.status_code, 201, booking.text)
        reservation_id = int(booking.json()["id"])

        def catalog_availability():
            response = self.backend.get(
                "/api/v1/resources/availability",
                headers=self.accounts["student"]["headers"],
                params={
                    "category": room["category"],
                    "startTime": body["startTime"],
                    "endTime": body["endTime"],
                    "availableOnly": "false",
                },
            )
            self.assertEqual(response.status_code, 200, response.text)
            return next(
                item for item in response.json()["items"]
                if item["id"] == room["id"]
            )["isAvailable"]

        self.assertFalse(catalog_availability())

        with self.reservation_db.begin() as connection:
            connection.execute(
                text(
                    "UPDATE reservations "
                    "SET checkin_deadline = now() - interval '1 second' "
                    "WHERE id = :id"
                ),
                {"id": reservation_id},
            )

        started_at = time.monotonic()
        deadline = started_at + 40
        row = None
        while time.monotonic() < deadline:
            with self.reservation_db.connect() as connection:
                row = connection.execute(text(
                    "SELECT r.status, r.no_show_at, r.released_at, "
                    "a.released_at AS allocation_released_at "
                    "FROM reservations r "
                    "JOIN resource_allocations a "
                    "ON a.reservation_id = r.id "
                    "WHERE r.id = :id"
                ), {"id": reservation_id}).one()
            if row.status == "NO_SHOW":
                break
            time.sleep(0.25)

        elapsed = time.monotonic() - started_at
        print(f"worker processed reservation {reservation_id} in {elapsed:.2f}s")
        self.assertIsNotNone(row)
        self.assertEqual(row.status, "NO_SHOW")
        self.assertIsNotNone(row.no_show_at)
        self.assertEqual(row.released_at, row.no_show_at)
        self.assertEqual(row.allocation_released_at, row.released_at)
        self.wait_for_queue_release(reservation_id)
        self.assertTrue(catalog_availability())

        rebooking = self.book(body, "other")
        self.assertEqual(rebooking.status_code, 201, rebooking.text)

        history = self.history()
        self.assertEqual(history.status_code, 200, history.text)
        item = next(
            item for item in history.json()["items"]
            if item["id"] == booking.json()["id"]
        )
        self.assertEqual(item["status"], "NO_SHOW")
        self.assertEqual(item["resource"], {
            key: room[key] for key in ("id", "name", "kind", "location")
        })
        self.assertEqual(datetime.fromisoformat(item["startTime"]), datetime.fromisoformat(body["startTime"]))
        self.assertEqual(datetime.fromisoformat(item["endTime"]), datetime.fromisoformat(body["endTime"]))

    def test_resource_changes_and_deletion_are_visible_without_copying_data(self):
        resource = self.create_resource()
        body = self.booking_body(resource)
        booking = self.book(body)
        self.assertEqual(booking.status_code, 201, booking.text)
        with self.backend_db.begin() as connection:
            connection.execute(text("UPDATE resources SET status = 'MAINTENANCE' WHERE id = :id"),
                               {"id": int(resource["id"])})
        inactive = self.book(self.booking_body(resource, offset=2))
        self.assertEqual(inactive.status_code, 409, inactive.text)
        self.assertEqual(inactive.json()["detail"]["code"], "RESOURCE_UNAVAILABLE")
        current = self.history()
        self.assertEqual(current.status_code, 200, current.text)
        item = next(item for item in current.json()["items"] if item["id"] == booking.json()["id"])
        self.assertEqual(item["resource"]["name"], resource["name"])

        with self.backend_db.begin() as connection:
            connection.execute(text("DELETE FROM resources WHERE id = :id"),
                               {"id": int(resource["id"])})
        current = self.history()
        self.assertEqual(current.status_code, 200, current.text)
        item = next(item for item in current.json()["items"] if item["id"] == booking.json()["id"])
        self.assertIsNone(item["resource"])
        self.assertEqual(item["resourceId"], resource["id"])
        missing = self.book(self.booking_body(resource, offset=2))
        self.assertEqual(missing.status_code, 404, missing.text)

    def test_current_status_and_role_override_an_existing_valid_token(self):
        resource = self.create_resource()
        account_id = int(self.accounts["other"]["id"])
        try:
            with self.backend_db.begin() as connection:
                connection.execute(text("UPDATE users SET status = 'SUSPENDED' WHERE id = :id"),
                                   {"id": account_id})
            self.assertEqual(self.history("other").status_code, 401)
            self.assertEqual(self.book(self.booking_body(resource), "other").status_code, 401)

            with self.backend_db.begin() as connection:
                connection.execute(text(
                    "UPDATE users SET status = 'ACTIVE', role = 'administrator' WHERE id = :id"
                ), {"id": account_id})
            self.assertEqual(self.history("other").status_code, 200)
            promoted = self.book(self.booking_body(resource), "other")
            self.assertEqual(promoted.status_code, 201, promoted.text)
        finally:
            with self.backend_db.begin() as connection:
                connection.execute(text(
                    "UPDATE users SET status = 'ACTIVE', role = 'student' WHERE id = :id"
                ), {"id": account_id})

    def test_missing_and_invalid_tokens_and_history_permissions(self):
        resource = self.create_resource()
        for headers in ({}, {"Authorization": "Bearer not-a-valid-jwt"}):
            with self.subTest(headers=headers):
                get = self.reservation.get("/api/v1/reservations", headers=headers)
                post = self.reservation.post(
                    "/api/v1/reservations", headers=headers, json=self.booking_body(resource),
                )
                for response in (get, post):
                    self.assertEqual(response.status_code, 401, response.text)
                    self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(self.history("admin").status_code, 200)

    def test_unreachable_backend_returns_retryable_errors_without_writing(self):
        resource = self.create_resource()
        with self.reservation_db.connect() as connection:
            before = connection.scalar(text("SELECT count(*) FROM reservations"))
        responses = (
            self.history(client=self.unavailable),
            self.book(self.booking_body(resource), client=self.unavailable),
        )
        for response in responses:
            self.assertEqual(response.status_code, 503, response.text)
            self.assertEqual(response.json()["detail"]["code"], "ACCOUNT_CHECK_UNAVAILABLE")
            self.assertTrue(response.json()["detail"]["retryable"])
            self.assertEqual(response.headers["Retry-After"], "5")
        with self.reservation_db.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM reservations")), before)
