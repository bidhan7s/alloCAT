# SCRUM-81 — Waitlist storage and queue constraints

The current Jira contract requires Waitlist-owned storage and migrations without
cross-service foreign keys. This supersedes the older shared-schema proposal's
foreign keys to backend users/resources and its single-backend architecture for
this task. Resource/account validation through APIs belongs to SCRUM-82.

## Storage contract

`waitlist_entries` stores an identity `id`, positive external `user_id` (student)
and `resource_id`, finite `desired_start`/`desired_end` (`timestamptz`, end > start),
`status`, `created_at` (join timestamp), and trigger-maintained `updated_at`.
Column names and uppercase statuses follow the existing database proposal.

Statuses: `WAITING` (default), `OFFERED`, `CLAIMED`, `OFFER_EXPIRED`, `CANCELLED`.
Active means `WAITING` or `OFFERED`. A partial unique index prevents duplicate
active `(user_id, resource_id, desired_start, desired_end)` entries, including
concurrent inserts. Terminal history remains stored and permits rejoining.

Each queue matches the exact `(resource_id, desired_start, desired_end)` tuple.
`app.repository.list_queue_entries` returns active entries ordered by
`(created_at, id)`. Timestamps with different offsets representing the same instant
identify the same interval. Merely overlapping intervals remain separate queues.
An index supports that exact queue lookup and ordering.

Joining does not create reservations or allocations. Endpoints, resource
availability validation, frontend controls, and offers are outside this ticket.

## Migration ownership and operation

The independent revision chain starts at `0001_waitlist_storage` and uses
`waitlist_alembic_version`, leaving backend `alembic_version` untouched. It can
share the configured PostgreSQL database. Autogeneration excludes tables owned
by other services. No existing backend migration is changed.

From the repository root, build the image and explicitly apply migrations:

```powershell
docker compose build waitlist
docker compose run --rm waitlist alembic upgrade head
```

For native development, from `waitlist/`, with its requirements installed:

```powershell
python -m alembic upgrade head
python -m ruff check .
python -m pytest -q
```

Set `WAITLIST_DATABASE_URL` for the service's target database. Tests instead use
`MIGRATION_TEST_DATABASE_URL` and create/drop only uniquely named test schemas.
Without that variable PostgreSQL tests skip; this does not verify migrations.

Tests cover migration/model parity, timestamp/default behavior, constraints,
duplicate races, rejoining, queue isolation/order, repeat upgrades with stored
data, downgrade/re-upgrade, and preservation of other services' tables/history.
Downgrading to `base` deliberately deletes Waitlist data; use only on disposable
databases or when that deletion is intended.
