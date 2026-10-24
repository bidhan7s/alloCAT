"""Room QR payload generation tests."""

import unittest

from app.modules.reservations.qr import (
    generate_room_qr_payload,
    parse_room_qr_payload,
)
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

    def test_parses_valid_boundary_ids(self):
        for room_id in (1, MAX_RESOURCE_ID):
            with self.subTest(room_id=room_id):
                self.assertEqual(
                    parse_room_qr_payload(f"room:{room_id}"),
                    room_id,
                )

    def test_parses_ordinary_room_id(self):
        self.assertEqual(parse_room_qr_payload("room:12"), 12)

    def test_rejects_malformed_payloads(self):
        payloads = (
            "rooms:12",
            "room",
            "room:0",
            "room:-1",
            "room:abc",
            "room:",
            "room: 12",
            " room:12",
            "room:12 ",
            "room:12\n",
            "room:012",
            "room:１２",
            f"room:{MAX_RESOURCE_ID + 1}",
            "room:" + "9" * 10_000,
        )
        for payload in payloads:
            with self.subTest(payload=payload[:40]):
                with self.assertRaises(ValueError):
                    parse_room_qr_payload(payload)

    def test_rejects_non_string_payloads(self):
        for payload in (None, 12, True, b"room:12"):
            with self.subTest(payload=payload):
                with self.assertRaises(TypeError):
                    parse_room_qr_payload(payload)
