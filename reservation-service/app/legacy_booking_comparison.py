"""Pure comparison of a legacy booking with its service-owned copy."""

from collections.abc import Mapping


RESERVATION_FIELDS = (
    "id", "user_id", "resource_id", "start_time", "end_time", "status",
    "checkin_deadline", "offer_id", "cancelled_at", "no_show_at",
    "released_at", "completed_at", "created_at", "updated_at",
)

ALLOCATION_FIELDS = (
    "id", "resource_id", "start_time", "end_time", "reservation_id",
    "offer_id", "released_at", "created_at",
)


def compare_legacy_booking(
    source_reservation: Mapping[str, object],
    source_allocation: Mapping[str, object],
    target_reservation: Mapping[str, object] | None,
    target_allocation: Mapping[str, object] | None,
) -> dict[str, str | tuple[str, ...]]:
    """Classify a pair; a differing existing row takes precedence over a missing one.

    Rows are mappings of stored column names to values. ``None`` is a SQL NULL;
    an absent target row is represented by ``None`` instead of a mapping.
    """
    missing_rows = tuple(
        name for name, row in (
            ("reservations", target_reservation),
            ("resource_allocations", target_allocation),
        ) if row is None
    )
    differing_fields = []
    absent = object()

    for name, fields, source, target in (
        ("reservations", RESERVATION_FIELDS, source_reservation, target_reservation),
        ("resource_allocations", ALLOCATION_FIELDS, source_allocation, target_allocation),
    ):
        for field in fields:
            if field not in source:
                raise ValueError(f"Source {name} row is missing {field}")
            if target is not None and source[field] != target.get(field, absent):
                differing_fields.append(f"{name}.{field}")

    if differing_fields:
        status = "conflict"
    elif len(missing_rows) == 2:
        status = "missing"
    elif missing_rows:
        status = "partial"
    else:
        status = "identical"

    return {
        "status": status,
        "missing_rows": missing_rows,
        "differing_fields": tuple(differing_fields),
    }
