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
