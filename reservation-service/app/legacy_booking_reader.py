"""Read one legacy booking through a caller-supplied database connection."""

from sqlalchemy import text
from sqlalchemy.engine import Connection


def list_legacy_reservation_ids(connection: Connection) -> list[int]:
    """Return source reservation IDs in ascending order."""
    return list(
        connection.execute(text("SELECT id FROM reservations ORDER BY id")).scalars()
    )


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


def load_target_booking(
    connection: Connection, reservation_id: int, allocation_id: int,
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """Look up target IDs, rejecting another allocation linked to the reservation."""
    other_allocation_id = connection.execute(
        text("""
            SELECT id FROM resource_allocations
            WHERE reservation_id = :reservation_id AND id <> :allocation_id
        """),
        {"reservation_id": reservation_id, "allocation_id": allocation_id},
    ).scalar_one_or_none()
    if other_allocation_id is not None:
        raise ValueError(
            f"Target allocation {other_allocation_id} already points to "
            f"reservation {reservation_id}; expected allocation {allocation_id}"
        )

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
    allocation = connection.execute(
        text("""
            SELECT id, resource_id, start_time, end_time, reservation_id,
                   offer_id, released_at, created_at
            FROM resource_allocations
            WHERE id = :allocation_id
        """),
        {"allocation_id": allocation_id},
    ).mappings().one_or_none()

    return (
        dict(reservation) if reservation is not None else None,
        dict(allocation) if allocation is not None else None,
    )
