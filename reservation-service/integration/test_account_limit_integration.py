"""SCRUM-99 through real login, account/resource HTTP reads, and PostgreSQL.

Only the isolated integration databases accepted by LiveServiceTestCase are used.
Each scenario provisions fresh accounts so other suites' bookings cannot affect
the cap. No HTTP responses, application dependencies, or clocks are mocked.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
from sqlalchemy import bindparam, text

from test_backend_integration import LiveServiceTestCase


class LiveAccountLimitIntegrationTests(LiveServiceTestCase):
    def new_account(self, role="student"):
        email = f"scrum99-{uuid4().hex}@example.com"
        password = "SCRUM-99 isolated account password!"
        registered = self.backend.post("/api/v1/auth/register", json={
            "name": "SCRUM-99 HTTP test", "email": email, "password": password,
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        account_id = registered.json()["id"]
        self.assertEqual(registered.json()["role"], "student")
        if role == "administrator":
            # Provision only this newly registered fictional test administrator.
            # Public registration must remain unable to grant administrator rights.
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
        return {"id": account_id, "headers": headers}

    def new_resources(self):
        return [self.create_resource(
            kind, name=f"SCRUM-99 HTTP {uuid4().hex[:12]}", category="scrum99-test",
        ) for kind in ("ROOM", "EQUIPMENT", "ROOM")]

    def book_for(self, account, resource, *, offset=0):
        return self.reservation.post(
            "/api/v1/reservations", headers=account["headers"],
            json=self.booking_body(resource, offset=offset),
        )

    def snapshot(self, account, resources):
        with self.reservation_db.connect() as connection:
            reservations = [dict(row) for row in connection.execute(text(
                "SELECT * FROM reservations WHERE user_id = :id ORDER BY id"
            ), {"id": int(account["id"])}).mappings()]
            # Include every allocation on these unique resources, so a rejected
            # request cannot hide a partial/orphan allocation outside the join.
            allocations = [dict(row) for row in connection.execute(text(
                "SELECT * FROM resource_allocations WHERE resource_id IN :ids ORDER BY id"
            ).bindparams(bindparam("ids", expanding=True)),
                {"ids": [int(resource["id"]) for resource in resources]}).mappings()]
        return reservations, allocations

    def assert_limit_error(self, response):
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["detail"]["code"], "RESERVATION_LIMIT_REACHED")
        self.assertEqual(response.json()["detail"]["fieldErrors"], [])
        self.assertIn("two", response.json()["detail"]["message"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_both_roles_share_the_cap_across_resources_and_booking_dates(self):
        for role in ("student", "administrator"):
            with self.subTest(role=role):
                account = self.new_account(role)
                resources = self.new_resources()
                rules = self.reservation.get(
                    "/api/v1/reservations/booking-rules", headers=account["headers"],
                )
                self.assertEqual(rules.status_code, 200, rules.text)
                self.assertEqual(rules.json()["maximumAccountReservations"], 2)
                self.assertEqual(rules.headers["Cache-Control"], "no-store")
                for offset, resource in zip((0, 24), resources[:2]):
                    created = self.book_for(account, resource, offset=offset)
                    self.assertEqual(created.status_code, 201, created.text)
                    self.assertEqual(created.json()["userId"], account["id"])
                before = self.snapshot(account, resources)
                self.assertEqual(tuple(map(len, before)), (2, 2))
                self.assert_limit_error(self.book_for(account, resources[2], offset=48))
                self.assertEqual(self.snapshot(account, resources), before)

    def test_student_cancellation_frees_capacity_and_preserves_history(self):
        account = self.new_account()
        resources = self.new_resources()
        created_ids = []
        for resource in resources[:2]:
            created = self.book_for(account, resource)
            self.assertEqual(created.status_code, 201, created.text)
            created_ids.append(created.json()["id"])
        self.assert_limit_error(self.book_for(account, resources[2]))
        cancelled = self.reservation.post(
            f"/api/v1/reservations/{created_ids[0]}/cancel", headers=account["headers"],
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "CANCELLED")
        replacement = self.book_for(account, resources[2])
        self.assertEqual(replacement.status_code, 201, replacement.text)
        created_ids.append(replacement.json()["id"])
        history = self.reservation.get("/api/v1/reservations", headers=account["headers"])
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(
            {item["id"]: item["status"] for item in history.json()["items"]},
            {created_ids[0]: "CANCELLED", created_ids[1]: "CONFIRMED", created_ids[2]: "CONFIRMED"},
        )
        reservations, allocations = self.snapshot(account, resources)
        self.assertEqual((len(reservations), len(allocations)), (3, 4))
        self.assertEqual(sum(row["released_at"] is None for row in allocations), 3)
        processing_holds = [row for row in allocations if row["queue_operation_id"] is not None]
        self.assertEqual(len(processing_holds), 1)
        self.assertIsNone(processing_holds[0]["released_at"])
        cancelled_allocation = next(
            row for row in allocations if str(row["reservation_id"]) == created_ids[0]
        )
        self.assertIsNotNone(cancelled_allocation["released_at"])

    def test_simultaneous_bookings_cannot_exceed_two_for_either_role(self):
        origins = [os.environ["LIVE_RESERVATION_API_URL"], os.getenv(
            "LIVE_RESERVATION_REPLICA_API_URL", os.environ["LIVE_RESERVATION_API_URL"],
        )]
        for role in ("student", "administrator"):
            for existing in (0, 1):
                with self.subTest(role=role, existing=existing):
                    account = self.new_account(role)
                    resources = self.new_resources()
                    if existing:
                        created = self.book_for(account, resources[0])
                        self.assertEqual(created.status_code, 201, created.text)
                    candidates = resources[existing:]
                    barrier = Barrier(len(candidates))
                    bodies = [self.booking_body(resource) for resource in candidates]

                    def attempt(index, body):
                        # Independent clients can target separate running replicas
                        # sharing Reservation storage; CI enables that stronger check.
                        with httpx.Client(base_url=origins[index % 2], timeout=15,
                                          trust_env=False) as client:
                            barrier.wait(timeout=5)
                            return client.post("/api/v1/reservations",
                                               headers=account["headers"], json=body)

                    with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
                        futures = [pool.submit(attempt, index, body)
                                   for index, body in enumerate(bodies)]
                        responses = [future.result(timeout=20) for future in futures]
                    self.assertEqual(
                        sorted(response.status_code for response in responses),
                        [201] * (2 - existing) + [409],
                        [response.text for response in responses],
                    )
                    for response in responses:
                        if response.status_code == 409:
                            self.assert_limit_error(response)
                        else:
                            self.assertEqual(response.json()["userId"], account["id"])
                    reservations, allocations = self.snapshot(account, resources)
                    self.assertEqual((len(reservations), len(allocations)), (2, 2))
                    self.assertTrue(all(row["status"] == "CONFIRMED" for row in reservations))
                    self.assertTrue(all(row["released_at"] is None for row in allocations))
                    self.assertEqual({row["id"] for row in reservations},
                                     {row["reservation_id"] for row in allocations})
