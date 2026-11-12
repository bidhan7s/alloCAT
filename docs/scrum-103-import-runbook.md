# SCRUM-103 Legacy Booking Import Runbook

**Status: preparation only. No live import or cutover is authorized yet.**

Use the [SCRUM-102 cutover plan](scrum-102-cutover-plan.md) for the full write
pause, backups of both databases, baseline checks, post-import validation, and
rollback. Waitlist data stays in the old `allocat` database; this command copies
only reservations and resource allocations.

## Connections and read-only preview

Set `LEGACY_DATABASE_URL` to the old backend PostgreSQL database and
`RESERVATION_DATABASE_URL` to the new Reservation PostgreSQL database. Supply
both through the process environment without putting passwords in this document
or command arguments. The command rejects the same host, port, and database on
both sides, even if the usernames differ.

From `reservation-service/`, preview without writing:

```bash
python -m app.legacy_booking_command
```

The preview reports `would copy`, `identical`, `partial`, or `conflict` for each
inspected source ID and prints totals; an allocation ID collision stops it with
an error. Resolve every partial pair, changed field, or ID collision before
applying. Repeat the preview after writes are paused so its result matches the
backup baseline.

## Apply gate and validation

**Unresolved team decision:** the six historical bookings are `CONFIRMED` with
unreleased allocations. The team must decide their disposition before any live
`--apply` or cutover. Until then, do not run the following command against live
databases.

After that decision, follow SCRUM-102: pause all booking and Waitlist writes,
verify both backups, record source and target baselines, and resolve target ID
collisions. Only then, with the intended databases confirmed, run from
`reservation-service/`:

```bash
python -m app.legacy_booking_command --apply
```

The command copies missing reservation/allocation pairs with their original IDs
and timestamps, advances both target identity sequences, then verifies every
source pair against every stored target field. Record its `copied`, `skipped`,
and `verified` counts. A failed verification stops the cutover; keep writes
paused and follow the SCRUM-102 rollback plan.

Also complete the SCRUM-102 read-only post-import comparisons for counts, ID
sets, links, check-ins, and Waitlist. In the Reservation database, compare
`max(id)` for each imported table with its identity sequence's `last_value`:

```sql
WITH ids AS (
    SELECT 'reservations' AS table_name, max(id) AS max_id FROM reservations
    UNION ALL
    SELECT 'resource_allocations', max(id) FROM resource_allocations
)
SELECT ids.table_name, ids.max_id, sequences.last_value AS sequence_last_value
FROM ids
JOIN pg_class AS sequence_class
  ON sequence_class.oid = pg_get_serial_sequence(ids.table_name, 'id')::regclass
JOIN pg_namespace AS namespace ON namespace.oid = sequence_class.relnamespace
JOIN pg_sequences AS sequences
  ON sequences.schemaname = namespace.nspname
 AND sequences.sequencename = sequence_class.relname;
```

For each nonempty table, require `sequence_last_value >= max_id`; do not use
`nextval` for this read-only check. Reopen writes only after all SCRUM-102
post-import checks pass.
