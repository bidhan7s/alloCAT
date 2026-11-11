# SCRUM-102 Local Inventory

**Local inspection on November 11, 2026**

## Database ownership and revisions

- Old backend database: `allocat`; backend-owned `reservations` and `resource_allocations`; migration revision `0002_reservations_allocations`.
- Reservation database: `allocat_reservations`; Reservation-service-owned `reservations`, `resource_allocations`, and `check_ins`; migration revision `0002_checkin_storage`.
- Waitlist tables are missing from the local backend database: `waitlist_alembic_version` and `waitlist_entries`.

## Counts, IDs, and sequences

| Database | Table | Rows | IDs | Identity sequence last value |
|---|---|---:|---|---:|
| Old backend | `reservations` | 6 | 1–6 | 6 |
| Old backend | `resource_allocations` | 6 | 1–6 | 6 |
| Old backend | `check_ins` | not present | — | — |
| Old backend | `waitlist_entries` | not present | — | — |
| Reservation | `reservations` | 0 | none | `NULL` |
| Reservation | `resource_allocations` | 0 | none | `NULL` |
| Reservation | `check_ins` | 0 | none | not checked |
| Reservation | `waitlist_entries` | not present | — | — |

## Old historical bookings

All six reservations use resource `26`, have status `CONFIRMED`, and have an unreleased allocation.

| Reservation ID | Allocation ID | Start (UTC) | End (UTC) |
|---:|---:|---|---|
| 1 | 1 | 2026-11-03 16:20 | 2026-11-03 16:35 |
| 2 | 2 | 2026-11-07 17:00 | 2026-11-07 18:00 |
| 3 | 3 | 2026-11-03 17:30 | 2026-11-03 18:00 |
| 4 | 4 | 2026-11-04 17:11 | 2026-11-04 18:11 |
| 5 | 5 | 2026-11-03 18:00 | 2026-11-03 19:00 |
| 6 | 6 | 2026-11-03 19:30 | 2026-11-03 21:00 |

No reservation had a missing allocation. There were zero conflicting pairs among unreleased allocations, and zero unreleased bookings current or future at the inspection time.

## Import compatibility

- The `reservations` and `resource_allocations` tables have matching columns and types in both databases.
- All six reservation/allocation pairs match on reservation ID, allocation `reservation_id`, resource ID, and start/end times.
- Preserving IDs `1–6` requires explicit identity-value insertion; the target identity sequences must then be advanced.
- The allocation composite foreign key requires its reservation ID, resource ID, and start/end times to match the reservation.
- The target database does not verify backend-owned `user_id` or `resource_id` records.
- **Unresolved decision:** the six historical bookings are `CONFIRMED` with unreleased allocations. No disposition has been decided.
