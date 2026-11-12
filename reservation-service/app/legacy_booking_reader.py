"""Read one legacy booking through a caller-supplied database connection."""

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.legacy_booking_comparison import compare_legacy_booking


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


def classify_legacy_booking(
    source_connection: Connection, target_connection: Connection, reservation_id: int,
) -> dict[str, str | tuple[str, ...]]:
    """Compare one source booking with its target rows without changing either database.

    Missing source rows and a target allocation linked under another ID raise
    the clear errors from the existing readers.
    """
    source_reservation, source_allocation = load_legacy_booking(
        source_connection, reservation_id,
    )
    target_reservation, target_allocation = load_target_booking(
        target_connection, reservation_id, source_allocation["id"],
    )
    return compare_legacy_booking(
        source_reservation, source_allocation, target_reservation, target_allocation,
    )


def verify_legacy_bookings(
    source_connection: Connection, target_connection: Connection,
) -> int:
    """Count exact source-to-target pairs, failing at the first mismatch."""
    matched = 0
    for reservation_id in list_legacy_reservation_ids(source_connection):
        result = classify_legacy_booking(
            source_connection, target_connection, reservation_id,
        )
        if result["status"] != "identical":
            raise ValueError(
                f"Reservation {reservation_id} is {result['status']}: "
                f"missing rows {result['missing_rows']}; "
                f"differing fields {result['differing_fields']}"
            )
        matched += 1
    return matched
