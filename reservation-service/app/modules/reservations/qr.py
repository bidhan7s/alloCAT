"""Generate simulated room QR payloads."""

from app.modules.reservations.schemas import MAX_RESOURCE_ID


def generate_room_qr_payload(room_id: int) -> str:
    """Return the canonical QR payload for a valid PostgreSQL room ID."""
    if isinstance(room_id, bool) or not isinstance(room_id, int):
        raise TypeError("room_id must be an integer")
    if not 0 < room_id <= MAX_RESOURCE_ID:
        raise ValueError("room_id must fit a positive PostgreSQL bigint")
    return f"room:{room_id}"
