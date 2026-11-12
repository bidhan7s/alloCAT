"""Copy one legacy booking using a caller-managed target transaction."""

from collections.abc import Mapping

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.legacy_booking_comparison import ALLOCATION_FIELDS, RESERVATION_FIELDS


def copy_legacy_booking(
    connection: Connection,
    reservation: Mapping[str, object],
    allocation: Mapping[str, object],
) -> None:
    """Insert both complete rows with original IDs; the caller owns the transaction."""
    reservation_values = {field: reservation[field] for field in RESERVATION_FIELDS}
    allocation_values = {field: allocation[field] for field in ALLOCATION_FIELDS}

    connection.execute(
        text(
            f"INSERT INTO reservations ({', '.join(RESERVATION_FIELDS)}) "
            "OVERRIDING SYSTEM VALUE VALUES "
            f"({', '.join(':' + field for field in RESERVATION_FIELDS)})"
        ),
        reservation_values,
    )
    connection.execute(
        text(
            f"INSERT INTO resource_allocations ({', '.join(ALLOCATION_FIELDS)}) "
            "OVERRIDING SYSTEM VALUE VALUES "
            f"({', '.join(':' + field for field in ALLOCATION_FIELDS)})"
        ),
        allocation_values,
    )
