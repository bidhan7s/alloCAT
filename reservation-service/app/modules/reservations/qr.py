"""Generate simulated room QR payloads."""

import re
from io import BytesIO

import segno

from app.modules.reservations.schemas import MAX_RESOURCE_ID

_ROOM_QR_PAYLOAD = re.compile(r"room:([1-9][0-9]{0,18})", re.ASCII)


def generate_room_qr_payload(room_id: int) -> str:
    """Return the canonical QR payload for a valid PostgreSQL room ID."""
    if isinstance(room_id, bool) or not isinstance(room_id, int):
        raise TypeError("room_id must be an integer")
    if not 0 < room_id <= MAX_RESOURCE_ID:
        raise ValueError("room_id must fit a positive PostgreSQL bigint")
    return f"room:{room_id}"


def generate_room_qr_svg(room_id: int) -> str:
    """Generate a standard black-on-white room QR code as an SVG string."""
    payload = generate_room_qr_payload(room_id)
    qr_code = segno.make_qr(payload)
    width, _ = qr_code.symbol_size(scale=1, border=4)
    scale = (160 + width - 1) // width

    output = BytesIO()
    qr_code.save(
        output,
        kind="svg",
        scale=scale,
        border=4,
        dark="black",
        light="white",
    )
    return output.getvalue().decode("utf-8")


def parse_room_qr_payload(payload: str) -> int:
    """Return the room ID from a canonical, in-range room QR payload."""
    if not isinstance(payload, str):
        raise TypeError("payload must be a string")
    if len(payload) > 24:
        raise ValueError("payload is not a valid room QR code")

    match = _ROOM_QR_PAYLOAD.fullmatch(payload)
    if match is None:
        raise ValueError("payload is not a valid room QR code")

    room_id = int(match.group(1))
    if room_id > MAX_RESOURCE_ID:
        raise ValueError("room ID exceeds the PostgreSQL bigint limit")
    return room_id


def validate_room_qr_payload(payload: str, expected_resource_id: int) -> int:
    """Return the parsed room ID if it matches the trusted expected resource."""
    if (
        isinstance(expected_resource_id, bool)
        or not isinstance(expected_resource_id, int)
    ):
        raise TypeError("expected_resource_id must be an integer")
    if not 0 < expected_resource_id <= MAX_RESOURCE_ID:
        raise ValueError("expected_resource_id must fit a positive PostgreSQL bigint")

    room_id = parse_room_qr_payload(payload)
    if room_id != expected_resource_id:
        raise ValueError("QR payload identifies a different room")
    return room_id
