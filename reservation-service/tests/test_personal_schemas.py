"""Personal reservation response validation and serialization."""

import unittest
from datetime import UTC, datetime

from pydantic import ValidationError

from app.modules.reservations.schemas import (
    PersonalReservation,
    PersonalReservationsResponse,
    ReservationResourceSummary,
)


class PersonalReservationSchemaTests(unittest.TestCase):
    def setUp(self):
        self.fields = {
            "id": "9007199254740993",
            "resource_id": "9007199254740995",
            "resource": None,
            "start_time": datetime(2030, 1, 6, 14, tzinfo=UTC),
            "end_time": datetime(2030, 1, 6, 15, tzinfo=UTC),
            "checkin_deadline": None,
            "status": "NO_SHOW",
        }

    def test_camel_case_serialization_keeps_null_history_and_exact_ids(self):
        result = PersonalReservationsResponse(items=[PersonalReservation(**self.fields)])

        self.assertEqual(result.model_dump(mode="json", by_alias=True), {"items": [{
            "id": "9007199254740993", "resourceId": "9007199254740995",
            "resource": None, "startTime": "2030-01-06T14:00:00Z",
            "endTime": "2030-01-06T15:00:00Z", "status": "NO_SHOW",
            "checkinDeadline": None,
        }]})

    def test_resource_must_be_explicit_even_when_null(self):
        self.fields.pop("resource")
        with self.assertRaises(ValidationError):
            PersonalReservation(**self.fields)

    def test_timestamps_require_timezone_information(self):
        for field in ("start_time", "end_time", "checkin_deadline"):
            with self.subTest(field=field):
                fields = {**self.fields, field: datetime(2030, 1, 6, 14)}
                with self.assertRaises(ValidationError):
                    PersonalReservation(**fields)

    def test_resource_kind_accepts_only_rooms_and_equipment(self):
        for kind in ("ROOM", "EQUIPMENT"):
            resource = ReservationResourceSummary(
                id="12", name="Resource", kind=kind, location="Library"
            )
            self.assertEqual(resource.kind, kind)
        with self.assertRaises(ValidationError):
            ReservationResourceSummary(
                id="12", name="Resource", kind="DESK", location="Library"
            )
