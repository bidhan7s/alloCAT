"""Copy one legacy booking using a caller-managed target transaction."""

from collections.abc import Mapping

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.legacy_booking_comparison import (
    ALLOCATION_FIELDS,
    RESERVATION_FIELDS,
    compare_legacy_booking,
)
from app.legacy_booking_reader import (
    list_legacy_reservation_ids,
    load_legacy_booking,
    load_target_booking,
)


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


def copy_missing_legacy_bookings(
    source_connection: Connection, target_engine: Engine,
) -> dict[str, int]:
    """Copy missing pairs one target transaction at a time; stop on mismatches."""
    reservation_ids = list_legacy_reservation_ids(source_connection)
    with target_engine.connect() as target_connection:
        for reservation_id in reservation_ids:
            reservation, allocation = load_legacy_booking(
                source_connection, reservation_id,
            )
            target_reservation, target_allocation = load_target_booking(
                target_connection, reservation_id, allocation["id"],
            )
            result = compare_legacy_booking(
                reservation, allocation, target_reservation, target_allocation,
            )
            if result["status"] in ("partial", "conflict"):
                raise ValueError(
                    f"Reservation {reservation_id} is {result['status']}: "
                    f"missing rows {result['missing_rows']}; "
                    f"differing fields {result['differing_fields']}"
                )

    counts = {"copied": 0, "skipped": 0}
    for reservation_id in reservation_ids:
        reservation, allocation = load_legacy_booking(source_connection, reservation_id)
        with target_engine.begin() as target_connection:
            target_reservation, target_allocation = load_target_booking(
                target_connection, reservation_id, allocation["id"],
            )
            result = compare_legacy_booking(
                reservation, allocation, target_reservation, target_allocation,
            )
            status = result["status"]
            if status == "missing":
                copy_legacy_booking(target_connection, reservation, allocation)
                outcome = "copied"
            elif status == "identical":
                outcome = "skipped"
            else:
                raise ValueError(
                    f"Reservation {reservation_id} is {status}: "
                    f"missing rows {result['missing_rows']}; "
                    f"differing fields {result['differing_fields']}"
                )
        counts[outcome] += 1

    with target_engine.begin() as target_connection:
        target_connection.execute(text("""
            DO $$
            DECLARE
                table_name text;
                highest_id bigint;
                identity_sequence regclass;
                sequence_last bigint;
            BEGIN
                FOREACH table_name IN ARRAY ARRAY[
                    'reservations', 'resource_allocations'
                ] LOOP
                    EXECUTE format('SELECT max(id) FROM %I', table_name)
                        INTO highest_id;
                    IF highest_id IS NULL THEN
                        CONTINUE;
                    END IF;
                    identity_sequence := CAST(
                        pg_get_serial_sequence(table_name, 'id') AS regclass
                    );
                    EXECUTE format('SELECT last_value FROM %s', identity_sequence)
                        INTO sequence_last;
                    PERFORM setval(
                        identity_sequence, GREATEST(sequence_last, highest_id), true
                    );
                END LOOP;
            END $$;
        """))
    return counts
