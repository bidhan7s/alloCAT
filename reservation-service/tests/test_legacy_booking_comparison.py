"""Pure comparisons of complete legacy booking rows."""

import unittest
from datetime import UTC, datetime, timedelta

from app.legacy_booking_comparison import compare_legacy_booking


class LegacyBookingComparisonTests(unittest.TestCase):
    def setUp(self):
        start = datetime(2026, 11, 3, 16, 20, tzinfo=UTC)
        end = start + timedelta(minutes=15)
        created = start - timedelta(days=1)
        self.reservation = {
            "id": 1,
            "user_id": 7,
            "resource_id": 26,
            "start_time": start,
            "end_time": end,
            "status": "CONFIRMED",
            "checkin_deadline": None,
            "offer_id": None,
            "cancelled_at": None,
            "no_show_at": None,
            "released_at": None,
            "completed_at": None,
            "created_at": created,
            "updated_at": created,
        }
        self.allocation = {
            "id": 1,
            "resource_id": 26,
            "start_time": start,
            "end_time": end,
            "reservation_id": 1,
            "offer_id": None,
            "released_at": None,
            "created_at": created,
        }

    def test_missing_when_neither_target_row_exists(self):
        self.assertEqual(
            compare_legacy_booking(self.reservation, self.allocation, None, None),
            {
                "status": "missing",
                "missing_rows": ("reservations", "resource_allocations"),
                "differing_fields": (),
            },
        )

    def test_identical_when_complete_target_rows_match(self):
        self.assertEqual(
            compare_legacy_booking(
                self.reservation,
                self.allocation,
                dict(self.reservation),
                dict(self.allocation),
            ),
            {"status": "identical", "missing_rows": (), "differing_fields": ()},
        )

    def test_partial_when_target_allocation_is_missing(self):
        self.assertEqual(
            compare_legacy_booking(
                self.reservation, self.allocation, dict(self.reservation), None,
            ),
            {
                "status": "partial",
                "missing_rows": ("resource_allocations",),
                "differing_fields": (),
            },
        )

    def test_partial_when_target_reservation_is_missing(self):
        self.assertEqual(
            compare_legacy_booking(
                self.reservation, self.allocation, None, dict(self.allocation),
            ),
            {
                "status": "partial",
                "missing_rows": ("reservations",),
                "differing_fields": (),
            },
        )


if __name__ == "__main__":
    unittest.main()
