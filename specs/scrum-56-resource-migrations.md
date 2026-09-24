# SCRUM-56: Resource models and migrations

The implemented resource contract follows the primary schema in the local
`docs/database-schema (3).md`, superseding the resource-table proposal in
`specs/scrum-55-resource-category-design.md`.

## Resource contract

Import `Resource` from `app.models`. The table contains:

- `id`: bigint, generated always as identity.
- `name` and `location`: required, nonempty varchar(120).
- `kind`: `ROOM` or `EQUIPMENT`.
- `category`: required, nonempty varchar(40).
- `equipment_type`: nonempty varchar(40) for equipment; null for rooms.
- `capacity`: positive integer for rooms; null for equipment.
- `features`: required PostgreSQL text array, default empty. Feature names must
  be lowercase, trimmed, and nonempty, without null elements. Nested arrays are
  rejected. In-place list changes are tracked by SQLAlchemy.
- `status`: varchar(20), default `ACTIVE`; also permits `DISABLED`, `MAINTENANCE`,
  and `RETIRED`. These are case-sensitive database values, not lowercase `active`.
- `created_at` and `updated_at`: timezone-aware timestamps; a database trigger
  refreshes `updated_at` on updates.

Category and features live on the resource row. There are no separate category,
feature, or resource-feature tables, and no resource code/description columns in
this schema. Indexes cover `(category, status)`, `(equipment_type, status)`, room
capacity, and features (GIN). Availability remains derived from time intervals
and allocations, not stored as a catalog status.

## Reservation and allocation safeguards

The existing reservation migration also enforces the reviewed schema rules:

- Generated-always identities and finite, ordered timestamps.
- Allocation resource/start/end must match the referenced reservation through a
  composite foreign key. Offer identifiers are unique when present.
- Deferred constraint triggers require exactly one unreleased allocation for a
  `CONFIRMED`, `AWAITING_CHECKIN`, or `ACTIVE` reservation, and none for terminal
  reservations. Booking and cancellation/release must commit atomically.
- Cancellation, no-show, and completion require their corresponding timestamp.
  Once recorded, a no-show timestamp is preserved through expiration.
- Ordinary room bookings (without an offer) store start time plus 15 minutes as
  their check-in deadline. Equipment has no assumed deadline.
- The GiST exclusion constraint rejects overlapping unreleased allocations and
  allows adjacent intervals.

The full schema also describes future modules. Offers, waitlists, policies,
check-ins, equipment loans, notifications, penalties, and idempotency tables are
not implemented here. Offer foreign keys/composite matching and pending-offer
allocation checks belong with the migration that introduces offers; offer-backed
bookings are not supported by this implementation yet. No API or UI was added.

## Migration ordering and existing databases

```text
0001_baseline -> 0002_users -> 0003_resource_catalog -> 0002_reservations_allocations
```

**These existing revisions were edited in place at the user's request; no new
revision was added.** Fresh databases and databases at `0002_users` can apply the
corrected schema. A database that already ran either edited revision will not
receive these changes by running `alembic upgrade head`. Its migration version
can say head while its tables still use the old contract.

Do not apply the edited downgrade scripts to an old-schema database: their
cleanup expects the corrected functions/tables. Existing databases require an
explicitly reviewed data/schema conversion, or a rebuild only if their data is
disposable and the owner approves it. No shared/application database was modified
or rebuilt during verification. Tests use uniquely named temporary schemas only.

## Verification

Install `backend/requirements.lock` in a virtual environment. From the repository
root, use a local PostgreSQL test database with schema-creation and `btree_gist`
extension privileges:

```powershell
$env:MIGRATION_TEST_DATABASE_URL = '<local PostgreSQL SQLAlchemy URL>'
.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml backend/tests -q
.venv/Scripts/python.exe -m ruff check backend alembic/versions/0003_resource_catalog.py alembic/versions/0002_reservations_allocations.py
```

Tests cover resource fields/defaults/indexes, ORM/migration consistency, invalid
inputs, array mutation, timestamp triggers, atomic allocation rules, concurrent
booking, and fresh upgrade/downgrade/re-upgrade. Database tests skip without
`MIGRATION_TEST_DATABASE_URL`; CI runs them against PostgreSQL in its migration
step. Tests do not claim compatibility with previously applied schema versions.
