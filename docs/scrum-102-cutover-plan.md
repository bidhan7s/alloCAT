# SCRUM-102 Cutover Plan

## Prerequisites

- Confirm the intended Compose project, service health, database names, and the
  unresolved disposition of the six historical `CONFIRMED`/unreleased bookings.
- Confirm that the Reservation database is at its expected migration revision
  and that no migration or seed command is part of this procedure.
- Prepare protected, timestamped backup storage with enough space for both
  database dumps. Keep Waitlist data in the main `allocat` database.
- Record the active routing and host-port configuration before pausing traffic.

## Pause all booking and waitlist writes

From the repository root, stop every Compose service that can accept or create
booking or Waitlist writes:

```bash
docker compose stop frontend waitlist reservation-worker reservation backend
```

Verify that `frontend`, `backend`, `reservation`, `reservation-worker`, and
`waitlist` are stopped before proceeding. This leaves `db` and
`reservation-db` available for controlled database operations.

## Back up both databases

After writes are paused, create custom-format dumps from inside the existing
database containers. Replace the destination paths with protected,
timestamped backup locations; do not overwrite an existing backup.

```bash
docker compose exec -T db sh -c \
  'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  > /secure/backup/allocat-before-scrum-102.dump

docker compose exec -T reservation-db sh -c \
  'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  > /secure/backup/allocat-reservations-before-scrum-102.dump
```

Check that both dump files exist, are non-empty, and are readable by the
designated restore operator before any import work. These commands are
documentation only and have not been run.

## Import validation

### Record before import

Use read-only SQL in both database containers to record source and target
baselines before any import:

- Record migration revisions and total row counts for reservations, allocations,
  and check-ins in each database. Check whether each table exists first; record
  absent tables as absent rather than querying them (the old database has no
  `check_ins` table locally).
- Record reservation and allocation ID sets, statuses, links, resource IDs,
  start/end timestamps, other timestamps, and `released_at` values in the old
  backend database.
- Record the target Reservation database's empty or existing ID sets and
  corresponding values.
- Record Waitlist row counts and IDs in the main `allocat` database, and record
  whether `waitlist_alembic_version` and `waitlist_entries` exist. Keep Waitlist
  data in the main database; the target Reservation database is not its store.

### Compare after import

Using read-only SQL, compare the recorded baselines with the target:

- Counts and ID sets for reservations, allocations, and check-ins.
- Each reservation-to-allocation link, including matching resource IDs and
  start/end timestamps.
- Statuses, timestamps, `released_at` values, and other imported values.
- Waitlist counts and IDs in the main `allocat` database, with its missing-table
  state explicitly reported if it remains missing.

Use ordered, set-based comparisons or exported read-only query results. Confirm
that every imported allocation has exactly one matching reservation and matching
resource and interval fields. Do not use `INSERT`, `UPDATE`, `DELETE`,
sequence-reset commands, migrations, seed commands, or any other write
operation during validation.

The six historical `CONFIRMED` bookings with unreleased allocations remain an
**unresolved decision**; record and compare that state without deciding or
changing it.

## Planned import order

Before import, decide the disposition of the six historical `CONFIRMED`
bookings with unreleased allocations. Keep Waitlist data in the old
`allocat` database.

1. Pause all booking and Waitlist writes, then back up both databases.
2. Check the target Reservation database for reservation and allocation ID
   collisions. If any exist, stop and get a reconciliation decision; do not
   silently renumber or discard records.
3. Copy reservations before their allocations, preserving IDs, timestamps,
   statuses, and release values.
4. Copy each allocation with its preserved ID and reservation link, then
   advance the target identity sequences.
5. Validate counts, IDs, links, values, timestamps, and Waitlist data before
   reopening writes.

## Rollback

If the import fails or post-import checks do not match, keep all booking and
Waitlist writes paused and stop the cutover. If changes were committed in the
Reservation database, restore it from its pre-import backup. Verify its
original counts and IDs before restarting services. Leave the old backend
database and its Waitlist data untouched throughout rollback.
