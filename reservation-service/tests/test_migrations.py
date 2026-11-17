"""PostgreSQL checkpoint checks, isolated in a temporary schema.

Set MIGRATION_TEST_DATABASE_URL to run; no extra test dependencies are required.
"""

import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.legacy_booking_copy import copy_legacy_booking, copy_missing_legacy_bookings
from app.legacy_booking_comparison import ALLOCATION_FIELDS, RESERVATION_FIELDS
from app.legacy_booking_reader import (
    classify_legacy_booking,
    list_legacy_reservation_ids,
    load_legacy_booking,
    load_target_booking,
    verify_legacy_bookings,
)

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2030, 1, 6, 14, tzinfo=UTC)
END = START + timedelta(hours=1)


class ReservationMigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
        if not database_url:
            raise unittest.SkipTest("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL checks")
        cls.admin = create_engine(database_url)
        cls.addClassCleanup(cls.admin.dispose)
        cls.schema = f"test_reservation_{uuid4().hex}"
        with cls.admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{cls.schema}"'))
        cls.addClassCleanup(cls._drop_schema)
        url = make_url(database_url).update_query_dict(
            {"options": f"-csearch_path={cls.schema},public"}
        )
        cls.database_url = url.render_as_string(hide_password=False)
        cls.engine = create_engine(url)
        cls.addClassCleanup(cls.engine.dispose)
        cls._migrate("upgrade", "head")
        with patch.dict(os.environ, {"DATABASE_URL": cls.database_url}):
            from app.core.db import Base
            from app.models import CheckIn, Reservation, ResourceAllocation

        cls.Base = Base
        cls.CheckIn = CheckIn
        cls.Reservation = Reservation
        cls.ResourceAllocation = ResourceAllocation

    @classmethod
    def _drop_schema(cls):
        with cls.admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{cls.schema}" CASCADE'))

    @classmethod
    def _migrate(cls, *args):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],
            cwd=ROOT,
            env={**os.environ, "DATABASE_URL": cls.database_url},
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise AssertionError(result.stderr)

    def setUp(self):
        with self.engine.begin() as connection:
            connection.execute(text(
                "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, check_ins, resource_allocations, reservations RESTART IDENTITY"
            ))

    def _booking(self, resource_id=1, start=START, end=END):
        reservation = self.Reservation(
            user_id=7, resource_id=resource_id, start_time=start, end_time=end,
            checkin_deadline=start + timedelta(minutes=15),
            updated_at=datetime(2000, 1, 1, tzinfo=UTC),
        )
        reservation.allocation = self.ResourceAllocation(
            resource_id=resource_id, start_time=start, end_time=end,
        )
        return reservation

    def _save_booking(self):
        with Session(self.engine) as session:
            reservation = self._booking()
            session.add(reservation)
            session.commit()
            return reservation.id

    @contextmanager
    def _two_booking_copy_source(self):
        with Session(self.engine) as session:
            bookings = (self._booking(resource_id=1), self._booking(resource_id=2))
            session.add_all(bookings)
            session.commit()
            ids = tuple(sorted(booking.id for booking in bookings))

        with self.engine.connect() as source:
            try:
                source.execute(text(
                    "CREATE TEMP TABLE reservations AS SELECT * FROM reservations"
                ))
                source.execute(text(
                    "CREATE TEMP TABLE resource_allocations AS "
                    "SELECT * FROM resource_allocations"
                ))
                source.commit()
                with self.engine.begin() as target:
                    target.execute(text(
                        "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, check_ins, resource_allocations, reservations "
                        "RESTART IDENTITY"
                    ))
                yield source, ids
            finally:
                source.rollback()
                source.execute(text(
                    "DROP TABLE IF EXISTS pg_temp.resource_allocations, "
                    "pg_temp.reservations"
                ))
                source.commit()

    def test_schema_matches_models_and_has_only_service_tables(self):
        inspector = inspect(self.engine)
        self.assertEqual(
            set(inspector.get_table_names()),
            {"reservations", "resource_allocations", "check_ins", "alembic_version",
             "queue_processing_operations", "queue_selection_attempts", "offers",
             "notifications"},
        )
        with self.engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_server_default": True})
            self.assertEqual(compare_metadata(context, self.Base.metadata), [])
            constraints = connection.execute(text(
                "SELECT conname FROM pg_constraint WHERE connamespace = "
                "current_schema()::regnamespace"
            )).scalars().all()
        self.assertIn("ex_resource_allocations_no_overlap", constraints)
        for table in ("reservations", "resource_allocations", "check_ins"):
            columns = inspector.get_columns(table)
            identity = next(column for column in columns if column["name"] == "id")
            self.assertTrue(identity["identity"]["always"])
            self.assertTrue(all(
                fk["referred_table"] in {"reservations", "offers", "queue_processing_operations"}
                for fk in inspector.get_foreign_keys(table)
            ))

    def test_orm_relationship_defaults_and_deadline_round_trip(self):
        reservation_id = self._save_booking()
        with Session(self.engine) as session:
            reservation = session.get(self.Reservation, reservation_id)
            self.assertEqual(reservation.status, "CONFIRMED")
            self.assertEqual(reservation.checkin_deadline, START + timedelta(minutes=15))
            self.assertEqual(reservation.allocation.reservation_id, reservation_id)
            self.assertIsNotNone(reservation.created_at.tzinfo)

    def test_load_legacy_booking_reads_complete_pair(self):
        reservation_id = self._save_booking()
        with Session(self.engine) as session:
            allocation_id = session.get(self.Reservation, reservation_id).allocation.id

        with self.engine.connect() as connection:
            reservation, allocation = load_legacy_booking(connection, reservation_id)

        self.assertEqual(reservation["id"], reservation_id)
        self.assertEqual(allocation["id"], allocation_id)
        self.assertEqual(allocation["reservation_id"], reservation["id"])
        self.assertEqual(set(reservation), {
            "id", "user_id", "resource_id", "start_time", "end_time", "status",
            "checkin_deadline", "offer_id", "cancelled_at", "no_show_at",
            "released_at", "completed_at", "created_at", "updated_at",
        })
        self.assertEqual(set(allocation), {
            "id", "resource_id", "start_time", "end_time", "reservation_id",
            "offer_id", "released_at", "created_at",
        })

    def test_copy_legacy_booking_preserves_every_stored_field(self):
        reservation_id = self._save_booking()
        with self.engine.connect() as connection:
            original_reservation, original_allocation = load_legacy_booking(
                connection, reservation_id,
            )

        with self.engine.begin() as connection:
            connection.execute(text(
                "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, check_ins, resource_allocations, reservations RESTART IDENTITY"
            ))
            copy_legacy_booking(connection, original_reservation, original_allocation)

        with self.engine.connect() as connection:
            copied_reservation, copied_allocation = load_legacy_booking(
                connection, reservation_id,
            )
        self.assertEqual(copied_reservation, original_reservation)
        self.assertEqual(copied_allocation, original_allocation)

    def test_copy_legacy_booking_rolls_back_reservation_on_bad_allocation(self):
        reservation_id = self._save_booking()
        with self.engine.connect() as connection:
            reservation, allocation = load_legacy_booking(connection, reservation_id)
        allocation["resource_id"] = reservation["resource_id"] + 1

        with self.engine.begin() as connection:
            connection.execute(text(
                "TRUNCATE offers, queue_selection_attempts, queue_processing_operations, check_ins, resource_allocations, reservations RESTART IDENTITY"
            ))

        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                copy_legacy_booking(connection, reservation, allocation)

        with self.engine.connect() as connection:
            remaining = connection.execute(text(
                "SELECT count(*) FROM reservations WHERE id = :reservation_id"
            ), {"reservation_id": reservation_id}).scalar_one()
        self.assertEqual(remaining, 0)

    def test_copy_missing_legacy_bookings_copies_then_skips_unchanged_pairs(self):
        with self._two_booking_copy_source() as (source, ids):
            originals = {booking_id: load_legacy_booking(source, booking_id)
                         for booking_id in ids}

            self.assertEqual(
                copy_missing_legacy_bookings(source, self.engine),
                {"copied": 2, "skipped": 0},
            )
            with self.engine.connect() as target:
                first_run = {booking_id: load_legacy_booking(target, booking_id)
                             for booking_id in ids}
            self.assertEqual(first_run, originals)

            self.assertEqual(
                copy_missing_legacy_bookings(source, self.engine),
                {"copied": 0, "skipped": 2},
            )
            with self.engine.connect() as target:
                second_run = {booking_id: load_legacy_booking(target, booking_id)
                              for booking_id in ids}
            self.assertEqual(second_run, originals)

    def test_copy_missing_legacy_bookings_retries_after_second_pair_fails(self):
        with self._two_booking_copy_source() as (source, ids):
            first_id, second_id = ids
            first_pair = load_legacy_booking(source, first_id)
            second_pair = load_legacy_booking(source, second_id)
            source.execute(text(
                "UPDATE resource_allocations SET resource_id = :wrong_resource_id "
                "WHERE reservation_id = :reservation_id"
            ), {
                "wrong_resource_id": second_pair[1]["resource_id"] + 1000,
                "reservation_id": second_id,
            })
            source.commit()

            with self.assertRaises(IntegrityError):
                copy_missing_legacy_bookings(source, self.engine)

            with self.engine.connect() as target:
                self.assertEqual(load_legacy_booking(target, first_id), first_pair)
                self.assertEqual(
                    load_target_booking(target, second_id, second_pair[1]["id"]),
                    (None, None),
                )

            source.execute(text(
                "UPDATE resource_allocations SET resource_id = :resource_id "
                "WHERE reservation_id = :reservation_id"
            ), {
                "resource_id": second_pair[1]["resource_id"],
                "reservation_id": second_id,
            })
            source.commit()
            self.assertEqual(
                copy_missing_legacy_bookings(source, self.engine),
                {"copied": 1, "skipped": 1},
            )
            with self.engine.connect() as target:
                self.assertEqual(load_legacy_booking(target, first_id), first_pair)
                self.assertEqual(load_legacy_booking(target, second_id), second_pair)

    def test_copy_missing_legacy_bookings_preflights_later_conflict(self):
        with self._two_booking_copy_source() as (source, ids):
            first_id, second_id = ids
            first_allocation_id = load_legacy_booking(source, first_id)[1]["id"]
            second_pair = load_legacy_booking(source, second_id)
            with self.engine.begin() as target:
                copy_legacy_booking(target, *second_pair)
                target.execute(text(
                    "UPDATE resource_allocations "
                    "SET created_at = created_at + interval '1 second' "
                    "WHERE id = :allocation_id"
                ), {"allocation_id": second_pair[1]["id"]})

            with self.assertRaises(ValueError) as error:
                copy_missing_legacy_bookings(source, self.engine)
            self.assertEqual(
                str(error.exception),
                f"Reservation {second_id} is conflict: missing rows (); "
                "differing fields ('resource_allocations.created_at',)",
            )
            with self.engine.connect() as target:
                self.assertEqual(
                    load_target_booking(target, first_id, first_allocation_id),
                    (None, None),
                )

    def test_copy_missing_legacy_bookings_advances_both_identity_sequences(self):
        with self._two_booking_copy_source() as (source, ids):
            highest_allocation_id = max(
                load_legacy_booking(source, booking_id)[1]["id"] for booking_id in ids
            )
            self.assertEqual(
                copy_missing_legacy_bookings(source, self.engine),
                {"copied": 2, "skipped": 0},
            )
            with self.engine.connect() as target:
                for table_name, highest_id in (
                    ("reservations", max(ids)),
                    ("resource_allocations", highest_allocation_id),
                ):
                    next_id = target.execute(text(
                        "SELECT nextval(pg_get_serial_sequence(:table_name, 'id'))"
                    ), {"table_name": table_name}).scalar_one()
                    self.assertGreater(next_id, highest_id)

    def test_copy_missing_legacy_bookings_repeat_never_rewinds_sequences(self):
        with self._two_booking_copy_source() as (source, _ids):
            copy_missing_legacy_bookings(source, self.engine)
            with self.engine.connect() as target:
                for table_name in ("reservations", "resource_allocations"):
                    target.execute(text(
                        "SELECT setval(pg_get_serial_sequence(:table_name, 'id'), "
                        "100, true)"
                    ), {"table_name": table_name})

            self.assertEqual(
                copy_missing_legacy_bookings(source, self.engine),
                {"copied": 0, "skipped": 2},
            )
            with self.engine.connect() as target:
                for table_name in ("reservations", "resource_allocations"):
                    next_id = target.execute(text(
                        "SELECT nextval(pg_get_serial_sequence(:table_name, 'id'))"
                    ), {"table_name": table_name}).scalar_one()
                    self.assertEqual(next_id, 101)

    def test_copy_missing_legacy_bookings_empty_tables_leave_sequences_ready(self):
        with self.engine.connect() as source:
            self.assertEqual(
                copy_missing_legacy_bookings(source, self.engine),
                {"copied": 0, "skipped": 0},
            )
        with self.engine.connect() as target:
            for table_name in ("reservations", "resource_allocations"):
                next_id = target.execute(text(
                    "SELECT nextval(pg_get_serial_sequence(:table_name, 'id'))"
                ), {"table_name": table_name}).scalar_one()
                self.assertEqual(next_id, 1)

    def test_verify_legacy_bookings_counts_two_exact_pairs(self):
        with self._two_booking_copy_source() as (source, _ids):
            copy_missing_legacy_bookings(source, self.engine)
            with self.engine.connect() as target:
                self.assertEqual(verify_legacy_bookings(source, target), 2)

    def test_verify_legacy_bookings_reports_changed_target_field(self):
        with self._two_booking_copy_source() as (source, ids):
            copy_missing_legacy_bookings(source, self.engine)
            second_id = ids[1]
            with self.engine.begin() as target:
                target.execute(text(
                    "UPDATE resource_allocations "
                    "SET created_at = created_at + interval '1 second' "
                    "WHERE reservation_id = :reservation_id"
                ), {"reservation_id": second_id})

            with self.engine.connect() as target:
                with self.assertRaises(ValueError) as error:
                    verify_legacy_bookings(source, target)
            self.assertEqual(
                str(error.exception),
                f"Reservation {second_id} is conflict: missing rows (); "
                "differing fields ('resource_allocations.created_at',)",
            )

    def test_list_legacy_reservation_ids_empty_then_sorted(self):
        with self.engine.connect() as connection:
            self.assertEqual(list_legacy_reservation_ids(connection), [])

        with Session(self.engine) as session:
            first = self._booking(resource_id=1)
            second = self._booking(resource_id=2)
            session.add_all((first, second))
            session.commit()
            expected_ids = sorted((first.id, second.id))

        with self.engine.connect() as connection:
            self.assertEqual(list_legacy_reservation_ids(connection), expected_ids)

    def test_classify_legacy_booking_identical_in_same_database(self):
        reservation_id = self._save_booking()

        with self.engine.connect() as source, self.engine.connect() as target:
            result = classify_legacy_booking(source, target, reservation_id)

        self.assertEqual(result, {
            "status": "identical",
            "missing_rows": (),
            "differing_fields": (),
        })

    def test_classify_legacy_booking_missing_from_empty_target(self):
        reservation_id = self._save_booking()

        with self.engine.connect() as source, self.engine.begin() as target:
            target.execute(text(
                "CREATE TEMP TABLE reservations ON COMMIT DROP AS "
                "SELECT * FROM reservations WHERE false"
            ))
            target.execute(text(
                "CREATE TEMP TABLE resource_allocations ON COMMIT DROP AS "
                "SELECT * FROM resource_allocations WHERE false"
            ))
            result = classify_legacy_booking(source, target, reservation_id)

        self.assertEqual(result, {
            "status": "missing",
            "missing_rows": ("reservations", "resource_allocations"),
            "differing_fields": (),
        })

    def test_load_target_booking_returns_none_for_both_missing_rows(self):
        with self.engine.connect() as connection:
            reservation, allocation = load_target_booking(connection, 101, 201)

        self.assertIsNone(reservation)
        self.assertIsNone(allocation)

    def test_load_target_booking_returns_complete_saved_pair(self):
        reservation_id = self._save_booking()
        with Session(self.engine) as session:
            allocation_id = session.get(self.Reservation, reservation_id).allocation.id

        with self.engine.connect() as connection:
            reservation, allocation = load_target_booking(
                connection, reservation_id, allocation_id,
            )

        self.assertIsNotNone(reservation)
        self.assertIsNotNone(allocation)
        self.assertEqual(reservation["id"], reservation_id)
        self.assertEqual(allocation["id"], allocation_id)
        self.assertEqual(allocation["reservation_id"], reservation_id)
        self.assertEqual(
            set(reservation), set(RESERVATION_FIELDS)
        )
        # This reader returns the legacy import projection, not new queue-owned
        # allocation fields introduced after the legacy booking schema.
        self.assertEqual(
            set(allocation), set(ALLOCATION_FIELDS)
        )
        with self.engine.connect() as connection:
            columns = self.ResourceAllocation.__table__.c
            stored = connection.execute(
                select(*(columns[field] for field in ALLOCATION_FIELDS))
                .where(columns.id == allocation_id)
            ).mappings().one()
            self.assertEqual(allocation, dict(stored))
            self.assertIsNone(connection.scalar(
                select(columns.queue_operation_id).where(columns.id == allocation_id)
            ))

    def test_load_target_booking_rejects_different_allocation_id_for_reservation(self):
        reservation_id = self._save_booking()
        with Session(self.engine) as session:
            allocation_id = session.get(self.Reservation, reservation_id).allocation.id
        expected_id = allocation_id + 1000

        with self.engine.connect() as connection:
            with self.assertRaises(ValueError) as error:
                load_target_booking(connection, reservation_id, expected_id)

        self.assertEqual(
            str(error.exception),
            f"Target allocation {allocation_id} already points to "
            f"reservation {reservation_id}; expected allocation {expected_id}",
        )

    def test_check_in_is_unique_per_reservation(self):
        reservation_id = self._save_booking()
        checked_in_at = START + timedelta(minutes=7)

        with Session(self.engine) as session:
            reservation = session.get(self.Reservation, reservation_id)
            check_in = self.CheckIn(
                checked_in_at=checked_in_at,
                method="QR",
            )
            reservation.check_in = check_in
            session.commit()
            check_in_id = check_in.id

        with Session(self.engine) as session:
            stored = session.get(self.CheckIn, check_in_id)
            self.assertEqual(stored.checked_in_at, checked_in_at)
            self.assertEqual(stored.reservation.id, reservation_id)
            self.assertEqual(stored.method, "QR")

        with self.assertRaises(IntegrityError) as error:
            with Session(self.engine) as session:
                session.add(self.CheckIn(
                    reservation_id=reservation_id,
                    checked_in_at=START + timedelta(minutes=12),
                    method="QR",
                ))
                session.commit()
        self.assertEqual(
            error.exception.orig.diag.constraint_name,
            "uq_check_ins_reservation_id",
        )

        with self.engine.connect() as connection:
            self.assertEqual(
                connection.scalar(text("SELECT checked_in_at FROM check_ins")),
                checked_in_at,
            )

    def test_additive_migration_preserves_existing_booking_storage(self):
        self._migrate("downgrade", "0001_reservation_storage")
        try:
            # Seed the historical schema without importing today's allocation
            # columns into an INSERT against revision 0001.
            with self.engine.begin() as connection:
                reservation_id = connection.scalar(text(
                    "INSERT INTO reservations "
                    "(user_id, resource_id, start_time, end_time, checkin_deadline) "
                    "VALUES (7, 1, :start, :end, :deadline) RETURNING id"
                ), {"start": START, "end": END,
                    "deadline": START + timedelta(minutes=15)})
                connection.execute(text(
                    "INSERT INTO resource_allocations "
                    "(reservation_id, resource_id, start_time, end_time) "
                    "VALUES (:id, 1, :start, :end)"
                ), {"id": reservation_id, "start": START, "end": END})
        finally:
            # A failing historical fixture must not break the schema for every
            # following test in this class.
            self._migrate("upgrade", "head")

        with self.engine.connect() as connection:
            reservation = connection.execute(text(
                "SELECT status, checkin_deadline, booking_notification_pending "
                "FROM reservations WHERE id = :id"
            ), {"id": reservation_id}).one()
            allocation = connection.execute(text(
                "SELECT reservation_id, resource_id, start_time, end_time, released_at "
                "FROM resource_allocations WHERE reservation_id = :id"
            ), {"id": reservation_id}).one()
            check_in_count = connection.scalar(text("SELECT count(*) FROM check_ins"))

        self.assertEqual(reservation.status, "CONFIRMED")
        self.assertFalse(reservation.booking_notification_pending)
        self.assertEqual(reservation.checkin_deadline, START + timedelta(minutes=15))
        self.assertEqual(allocation.reservation_id, reservation_id)
        self.assertEqual(allocation.resource_id, 1)
        self.assertEqual(allocation.start_time, START)
        self.assertEqual(allocation.end_time, END)
        self.assertIsNone(allocation.released_at)
        self.assertEqual(check_in_count, 0)

    def test_overlap_rolls_back_the_entire_booking(self):
        self._save_booking()
        with self.assertRaises(IntegrityError) as error:
            with Session(self.engine) as session:
                session.add(self._booking(start=START + timedelta(minutes=30)))
                session.commit()
        self.assertEqual(error.exception.orig.diag.constraint_name, "ex_resource_allocations_no_overlap")
        with self.engine.connect() as connection:
            for table in ("reservations", "resource_allocations"):
                self.assertEqual(connection.scalar(text(f"SELECT count(*) FROM {table}")), 1)

    def test_adjacent_bookings_and_different_resources_are_allowed(self):
        with Session(self.engine) as session:
            session.add_all([
                self._booking(), self._booking(start=END, end=END + timedelta(hours=1)),
                self._booking(resource_id=2),
            ])
            session.commit()

    def test_partial_release_and_cancellation_are_rejected(self):
        self._save_booking()
        for statement in (
            "DELETE FROM resource_allocations",
            "UPDATE resource_allocations SET released_at = now()",
            "UPDATE reservations SET status = 'CANCELLED', cancelled_at = now()",
        ):
            with self.subTest(statement=statement), self.assertRaises(IntegrityError) as error:
                with self.engine.begin() as connection:
                    connection.execute(text(statement))
            self.assertEqual(error.exception.orig.diag.constraint_name, "ck_reservations_allocation_state")

    def test_atomic_cancellation_preserves_history_and_allows_rebooking(self):
        reservation_id = self._save_booking()
        with self.engine.begin() as connection:
            connection.execute(text(
                "UPDATE reservations SET status = 'CANCELLED', "
                "cancelled_at = now(), released_at = now()"
            ))
            connection.execute(text("UPDATE resource_allocations SET released_at = now()"))
        self._save_booking()
        with Session(self.engine) as session:
            original = session.get(self.Reservation, reservation_id)
            self.assertEqual(original.status, "CANCELLED")
            self.assertIsNotNone(original.allocation.released_at)
            self.assertGreater(original.updated_at, datetime(2000, 1, 1, tzinfo=UTC))

    def test_mismatched_resource_or_time_is_rejected(self):
        self._save_booking()
        for change in ("resource_id = 2", "start_time = start_time + interval '1 minute'"):
            with self.subTest(change=change), self.assertRaises(IntegrityError) as error:
                with self.engine.begin() as connection:
                    connection.execute(text(f"UPDATE resource_allocations SET {change}"))
            self.assertEqual(error.exception.orig.diag.constraint_name, "fk_resource_allocations_reservation")

    def test_status_time_and_timestamp_constraints(self):
        self._save_booking()
        changes = {
            "status = 'INVALID'": "ck_reservations_status",
            "end_time = start_time": "ck_reservations_time_order",
            "end_time = 'infinity'": "ck_reservations_finite_times",
            "status = 'CANCELLED'": "ck_reservations_cancelled_at",
            "status = 'NO_SHOW'": "ck_reservations_no_show_at",
            "status = 'COMPLETED'": "ck_reservations_completed_at",
        }
        for change, constraint in changes.items():
            with self.subTest(change=change), self.assertRaises(IntegrityError) as error:
                with self.engine.begin() as connection:
                    connection.execute(text(f"UPDATE reservations SET {change}"))
            self.assertEqual(error.exception.orig.diag.constraint_name, constraint)

    def test_no_show_timestamp_and_stored_deadline_are_preserved(self):
        self._save_booking()
        with self.engine.begin() as connection:
            connection.execute(text(
                "UPDATE reservations SET status = 'NO_SHOW', no_show_at = now(), released_at = now()"
            ))
            connection.execute(text("UPDATE resource_allocations SET released_at = now()"))
        with self.assertRaises(IntegrityError) as error:
            with self.engine.begin() as connection:
                connection.execute(text("UPDATE reservations SET no_show_at = no_show_at + interval '1 second'"))
        self.assertEqual(error.exception.orig.diag.constraint_name, "ck_reservations_no_show_preserved")
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.scalar(text("SELECT checkin_deadline FROM reservations")),
                START + timedelta(minutes=15),
            )

    def test_concurrent_overlap_has_exactly_one_winner(self):
        barrier = Barrier(2)

        def attempt():
            for retry in range(2):
                try:
                    with self.engine.begin() as connection:
                        connection.execute(text("SET LOCAL statement_timeout = '10s'"))
                        reservation_id = connection.scalar(text(
                            "INSERT INTO reservations (user_id, resource_id, start_time, end_time) "
                            "VALUES (7, 1, :start, :end) RETURNING id"
                        ), {"start": START, "end": END})
                        if retry == 0:
                            barrier.wait(timeout=10)
                        connection.execute(text(
                            "INSERT INTO resource_allocations "
                            "(reservation_id, resource_id, start_time, end_time) "
                            "VALUES (:id, 1, :start, :end)"
                        ), {"id": reservation_id, "start": START, "end": END})
                    return "booked"
                except IntegrityError as error:
                    if error.orig.diag.constraint_name != "ex_resource_allocations_no_overlap":
                        raise
                    return "conflict"
                except OperationalError as error:
                    # GiST overlap checks may abort one transaction as a deadlock
                    # victim. Match booking's single retry after full rollback.
                    if retry == 0 and getattr(error.orig, "sqlstate", None) == "40P01":
                        continue
                    raise

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: attempt(), range(2)))
        self.assertEqual(sorted(results), ["booked", "conflict"])
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM reservations")), 1)
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM resource_allocations")), 1)
            self.assertEqual(connection.scalar(text(
                "SELECT count(*) FROM reservations r JOIN resource_allocations a "
                "ON a.reservation_id = r.id AND a.resource_id = r.resource_id "
                "AND a.start_time = r.start_time AND a.end_time = r.end_time "
                "WHERE r.status = 'CONFIRMED' AND a.released_at IS NULL"
            )), 1)

    def test_z_downgrade_and_upgrade_are_repeatable(self):
        self._migrate("downgrade", "base")
        self.assertEqual(inspect(self.engine).get_table_names(), ["alembic_version"])
        self._migrate("upgrade", "head")
        self.test_schema_matches_models_and_has_only_service_tables()


if __name__ == "__main__":
    unittest.main()
