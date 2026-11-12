"""Command behavior without database connections."""

import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import MagicMock, patch

from app.legacy_booking_command import main


class LegacyBookingCommandTests(unittest.TestCase):
    def setUp(self):
        self.source_url = "postgresql+psycopg://old:old-secret@old-db/allocat"
        self.target_url = (
            "postgresql+psycopg://new:new-secret@new-db/allocat_reservations"
        )
        self.source_engine = MagicMock()
        self.target_engine = MagicMock()
        self.source_connection = object()
        self.target_connection = object()
        self.source_engine.connect.return_value.__enter__.return_value = (
            self.source_connection
        )
        self.target_engine.connect.return_value.__enter__.return_value = (
            self.target_connection
        )

    def run_command(self, args=(), target_url=None):
        output = StringIO()
        errors = StringIO()
        environment = {
            "LEGACY_DATABASE_URL": self.source_url,
            "RESERVATION_DATABASE_URL": target_url or self.target_url,
        }
        with (
            patch.dict(os.environ, environment, clear=True),
            patch(
                "app.legacy_booking_command.create_engine",
                side_effect=(self.source_engine, self.target_engine),
            ) as create_engine,
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            result = main(list(args))
        return result, output.getvalue(), errors.getvalue(), create_engine

    @patch("app.legacy_booking_command.verify_legacy_bookings")
    @patch("app.legacy_booking_command.copy_missing_legacy_bookings")
    @patch("app.legacy_booking_command.classify_legacy_booking")
    @patch("app.legacy_booking_command.list_legacy_reservation_ids")
    def test_preview_never_copies(self, list_ids, classify, copy, verify):
        list_ids.return_value = [11]
        classify.return_value = {
            "status": "missing",
            "missing_rows": ("reservations", "resource_allocations"),
            "differing_fields": (),
        }

        result, output, errors, _ = self.run_command()

        self.assertEqual(result, 0)
        self.assertEqual(errors, "")
        self.assertIn("Reservation 11: would copy", output)
        copy.assert_not_called()
        verify.assert_not_called()

    @patch("app.legacy_booking_command.verify_legacy_bookings")
    @patch("app.legacy_booking_command.copy_missing_legacy_bookings")
    def test_apply_copies_then_verifies(self, copy, verify):
        order = []
        copy.side_effect = lambda *_: order.append("copy") or {
            "copied": 2, "skipped": 1,
        }
        verify.side_effect = lambda *_: order.append("verify") or 3

        result, output, errors, _ = self.run_command(("--apply",))

        self.assertEqual(result, 0)
        self.assertEqual(errors, "")
        self.assertEqual(order, ["copy", "verify"])
        copy.assert_called_once_with(self.source_connection, self.target_engine)
        verify.assert_called_once_with(
            self.source_connection, self.target_connection,
        )
        self.assertIn("Copied: 2; skipped: 1; verified: 3", output)

    @patch("app.legacy_booking_command.copy_missing_legacy_bookings")
    def test_same_database_stops_before_creating_engines(self, copy):
        target_url = "postgresql+psycopg://other:other-secret@old-db:5432/allocat"

        result, output, errors, create_engine = self.run_command(
            ("--apply",), target_url=target_url,
        )

        self.assertEqual(result, 1)
        self.assertEqual(output, "")
        self.assertIn("different database locations", errors)
        self.assertNotIn("secret", errors)
        create_engine.assert_not_called()
        copy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
