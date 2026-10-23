"""Room QR payload generation tests."""

import xml.etree.ElementTree as ET
import unittest
from unittest.mock import patch

import app.modules.reservations.qr as qr_module
from app.modules.reservations.qr import (
    generate_room_qr_payload,
    generate_room_qr_svg,
    parse_room_qr_payload,
    validate_room_qr_payload,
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

    def test_validates_matching_normal_and_boundary_room_ids(self):
        for room_id in (12, 1, MAX_RESOURCE_ID):
            with self.subTest(room_id=room_id):
                self.assertEqual(
                    validate_room_qr_payload(f"room:{room_id}", room_id),
                    room_id,
                )

    def test_rejects_wrong_room_payloads(self):
        for payload, expected_resource_id in (("room:13", 12), ("room:12", 13)):
            with self.subTest(
                payload=payload, expected_resource_id=expected_resource_id
            ):
                with self.assertRaises(ValueError):
                    validate_room_qr_payload(payload, expected_resource_id)

    def test_rejects_malformed_and_non_string_payloads(self):
        for payload in ("room:abc", "room:012", "room:12\n"):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    validate_room_qr_payload(payload, 12)

        for payload in (None, 12, True, b"room:12"):
            with self.subTest(payload=payload):
                with self.assertRaises(TypeError):
                    validate_room_qr_payload(payload, 12)

    def test_rejects_invalid_expected_resource_ids(self):
        for expected_resource_id in (True, False, "12", 12.0, None):
            with self.subTest(expected_resource_id=expected_resource_id):
                with self.assertRaises(TypeError):
                    validate_room_qr_payload("room:12", expected_resource_id)

        for expected_resource_id in (0, -1, MAX_RESOURCE_ID + 1):
            with self.subTest(expected_resource_id=expected_resource_id):
                with self.assertRaises(ValueError):
                    validate_room_qr_payload("room:12", expected_resource_id)

    def test_generates_well_formed_square_svg_for_valid_ids(self):
        for room_id in (1, 12, MAX_RESOURCE_ID):
            with self.subTest(room_id=room_id):
                svg = generate_room_qr_svg(room_id)
                root = ET.fromstring(svg)
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")

                width = int(root.attrib["width"])
                height = int(root.attrib["height"])
                self.assertGreaterEqual(width, 160)
                self.assertEqual(width, height)

                paths = root.findall(".//{http://www.w3.org/2000/svg}path")
                self.assertTrue(any(path.get("fill") == "#fff" for path in paths))
                qr_path = next(
                    path for path in paths if path.get("class") == "qrline"
                )
                self.assertEqual(qr_path.get("stroke"), "#000")
                self.assertTrue(qr_path.get("d", "").startswith("M4 4.5"))

    def test_configures_standard_qr_payload_and_svg_options(self):
        def write_test_svg(_qr_code, output, **_options):
            output.write(b"<svg xmlns='http://www.w3.org/2000/svg'/>")

        with (
            patch.object(
                qr_module.segno,
                "make_qr",
                wraps=qr_module.segno.make_qr,
            ) as make_qr,
            patch.object(
                qr_module.segno.QRCode,
                "save",
                autospec=True,
                side_effect=write_test_svg,
            ) as save,
        ):
            svg = generate_room_qr_svg(12)

        self.assertEqual(svg, "<svg xmlns='http://www.w3.org/2000/svg'/>")
        make_qr.assert_called_once_with("room:12")
        save.assert_called_once()
        options = save.call_args.kwargs
        self.assertEqual(options["kind"], "svg")
        self.assertEqual(options["border"], 4)
        self.assertIsInstance(options["scale"], int)
        self.assertEqual(options["dark"], "black")
        self.assertEqual(options["light"], "white")
        qr_code = save.call_args.args[0]
        symbol_width, _ = qr_code.symbol_size(scale=1, border=4)
        self.assertGreaterEqual(options["scale"] * symbol_width, 160)

    def test_rejects_invalid_ids_with_their_specific_errors(self):
        for room_id in (True, False, "12", 12.0, None):
            with self.subTest(room_id=room_id):
                with self.assertRaises(TypeError):
                    generate_room_qr_svg(room_id)

        for room_id in (0, -1, MAX_RESOURCE_ID + 1):
            with self.subTest(room_id=room_id):
                with self.assertRaises(ValueError):
                    generate_room_qr_svg(room_id)
