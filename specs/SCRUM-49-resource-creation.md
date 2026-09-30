# SCRUM-49: administrator resource creation

`POST /api/v1/resources` requires a bearer JWT and a current, active database
user whose role is `administrator`. Missing/invalid authentication returns `401`
with a bearer challenge; a signed-in student or unknown role returns `403`.
These errors use the shared authentication error envelope. The request cannot
set the acting user's role or the resource's ID/timestamps.

Example room request:

```json
{
  "name": "Library study room",
  "kind": "ROOM",
  "category": "study_room",
  "location": "Library floor 2",
  "capacity": 4,
  "features": ["whiteboard", "wi-fi"]
}
```

Equipment uses `kind: "EQUIPMENT"`, requires a nonempty `equipmentType`, and
omits `capacity` or sets it to null. Rooms require an integer `capacity` from 1
through 2147483647 and omit `equipmentType` or set it to null. Name/location are
limited to 120 characters; category/equipmentType to 40. Text is trimmed;
feature names are trimmed, lowercased, and deduplicated. Empty feature names,
null elements, nested lists, null characters in text, and unknown request fields
return `422` with the shared `detail.code`, `detail.message`, and
`detail.fieldErrors` envelope (`VALIDATION_ERROR`). Categories are free text under the current
database schema; no category/feature lookup tables are added.

`features` defaults to `[]`; `status` defaults to `ACTIVE`. The accepted status
values are `ACTIVE`, `DISABLED`, `MAINTENANCE`, and `RETIRED`. Availability is
derived separately; `RESERVED` and `IN_USE` are not inventory statuses.

Success returns `201` and the saved fields plus `id` as a decimal string and
database-generated `createdAt`/`updatedAt` timestamps. JSON uses camelCase for
`equipmentType`, `createdAt`, and `updatedAt`. The write commits and refreshes
the SQLAlchemy resource; failed database writes roll back. Unexpected failures
return a generic JSON `500 INTERNAL_ERROR`, without SQL or submitted values.
Responses use `Cache-Control: no-store`.
Duplicate resource names are permitted by the database contract.

## Integration and product checks

Integration reviewed against remote main `208c403` on September 29, 2026.
Main already includes the same SCRUM-48 role dependencies, resource model,
and migrations. SCRUM-49 adds no schema changes and does not change shared
role checks, authentication, catalog, reservation, or frontend behavior.

Creation uses separate `creation_*.py` files. When rebasing, preserve all
registrations in `app/api/router.py`: health, auth, users, reservations,
resource availability, and resource creation. The other expected conflict is
only the module description in `resources/__init__.py`.

Main's catalog reads PostgreSQL and returns string IDs. A new ACTIVE resource
is visible through `/api/v1/resources/availability`; non-ACTIVE resources are
intentionally excluded. Creation preserves database uppercase statuses while
availability presents lowercase statuses. Clients must respect each endpoint's
existing contract; changing the catalog vocabulary requires coordination with
its owner, not an unrelated change in this task.

SCRUM-20 and SCRUM-40 have frontend work on separate branches; SCRUM-57 adds
seeding. None needs to be imported to complete creation. SCRUM-58 list/detail
work remains in progress in Jira. Its owner should preserve this POST route
when adding GET list/detail routes. Future branch changes require a fresh
integration check; this review is not a guarantee against future conflicts.

Checked against local `docs/PRD.md`, `docs/database-schema.md`, and the versioned
permissions matrix: the path and administrator restriction match the PRD and
all resource constraints match the schema. Full resource management is planned
for Sprint 3; SCRUM-49 explicitly delivers creation now to exercise Sprint 1
authorization. Edit/disable operations and existing-booking policy remain
outside this task.

## Validation

Run `ruff check .` and `pytest` from `backend/`. Set
`MIGRATION_TEST_DATABASE_URL` to a disposable PostgreSQL database to include
migration and persistence tests. Do not run independent migration suites
concurrently against the same database: the extension lifecycle is shared
across schemas. Use separate databases per suite.

On Python 3.12 and PostgreSQL 16, SCRUM-49 passed 123 tests without skips.
A temporary source copy of main `208c403` plus this implementation and combined
router registrations passed 166 tests without skips; backend lint passed.
Main's unchanged frontend passed 12 tests, lint, type checking, and production
build under Node 22. A separate PostgreSQL-backed integration check verified
real administrator/student login, denied anonymous/student creation, admin
creation, catalog visibility, student booking, and exclusion from availability
after booking. No branch was rebased or merged to run these checks.

Tests cover JSON validation/server-error contracts, rejected PostgreSQL null
characters, real database role lookup, room/equipment persistence, role
revocation with an existing token, authorization failures without writes, and
transaction rollback. Re-run the full checks after the actual rebase and any
subsequent changes to main. Existing databases created from older in-place
migration versions must be checked for schema drift separately; an Alembic
revision label alone does not prove their schema matches.
