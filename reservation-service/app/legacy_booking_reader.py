"""Read one legacy booking through a caller-supplied database connection."""

from sqlalchemy import text
from sqlalchemy.engine import Connection


def load_legacy_booking(
    connection: Connection, reservation_id: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Return complete reservation and allocation rows, or name the missing row."""
    reservation = connection.execute(
        text("""
            SELECT id, user_id, resource_id, start_time, end_time, status,
                   checkin_deadline, offer_id, cancelled_at, no_show_at,
                   released_at, completed_at, created_at, updated_at
            FROM reservations
            WHERE id = :reservation_id
        """),
        {"reservation_id": reservation_id},
    ).mappings().one_or_none()
    if reservation is None:
        raise LookupError(f"Legacy reservation {reservation_id} is missing")

    allocation = connection.execute(
        text("""
            SELECT id, resource_id, start_time, end_time, reservation_id,
                   offer_id, released_at, created_at
            FROM resource_allocations
            WHERE reservation_id = :reservation_id
        """),
        {"reservation_id": reservation_id},
    ).mappings().one_or_none()
    if allocation is None:
        raise LookupError(
            f"Legacy allocation for reservation {reservation_id} is missing"
        )

    return dict(reservation), dict(allocation)
