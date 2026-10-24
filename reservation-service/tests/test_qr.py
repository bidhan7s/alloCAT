"""Room QR payload generation tests."""

import unittest

from app.modules.reservations.qr import generate_room_qr_payload
from app.modules.reservations.schemas import MAX_RESOURCE_ID


class RoomQrPayloadTests(unittest.TestCase):
    def test_generates_payloads_for_valid_ids(self):
        for room_id in (1, 12, MAX_RESOURCE_ID):
            with self.subTest(room_id=room_id):
                self.assertEqual(
                    generate_room_qr_payload(room_id),
                    f"room:{room_id}",
                )

    def test_rejects_booleans_and_non_integer_ids(self):
        for room_id in (True, False, "12", 12.0, None):
            with self.subTest(room_id=room_id):
                with self.assertRaises(TypeError):
                    generate_room_qr_payload(room_id)

    def test_rejects_out_of_range_ids(self):
        for room_id in (0, -1, MAX_RESOURCE_ID + 1):
            with self.subTest(room_id=room_id):
                with self.assertRaises(ValueError):
                    generate_room_qr_payload(room_id)
