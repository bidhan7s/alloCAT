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
null elements, nested lists, and unknown request fields return `422` with
FastAPI's validation detail list. Categories are free text under the current
database schema; no category/feature lookup tables are added.

`features` defaults to `[]`; `status` defaults to `ACTIVE`. The accepted status
values are `ACTIVE`, `DISABLED`, `MAINTENANCE`, and `RETIRED`. Availability is
derived separately; `RESERVED` and `IN_USE` are not inventory statuses.

Success returns `201` and the saved fields plus `id` as a decimal string and
database-generated `createdAt`/`updatedAt` timestamps. JSON uses camelCase for
`equipmentType`, `createdAt`, and `updatedAt`. The write commits and refreshes
the SQLAlchemy resource; failed database operations roll back and propagate.
Duplicate resource names are permitted by the database contract.

## Integration and product checks

The September 26 Bitbucket check found main at `d8e03a2` and SCRUM-49 and
SCRUM-48 at `e74c18b`. Authentication, shared role dependencies, and the resource
model are already on SCRUM-49. No model or migration change is needed.

The active SCRUM-18/SCRUM-19 catalog branch at `23cf972` adds
`resources/router.py` and changes `app/api/router.py`. Creation uses
`creation_router.py`, `creation_schemas.py`, and `creation_repository.py` to
avoid competing implementations of that router. During integration preserve
both router registrations in `app/api/router.py`. The catalog currently uses
demo data and a fixed category/feature list, so newly persisted resources will
need database-backed catalog work to appear there. Its numeric IDs and lowercase
statuses also differ from this schema-aligned creation response.

The SCRUM-39 booking branch at `bdb0ee2` also modifies `app/api/router.py`;
preserve its registration alongside creation. The user-role changes are
reused without alteration. SCRUM-55's normalized-category proposal differs
from the installed resource model; this task follows the current model and
local database schema, leaving that redesign to its owner.

Checked against local `docs/PRD.md`, `docs/database-schema.md`, and the versioned
permissions matrix: the path and administrator restriction match the PRD and
all resource constraints match the schema. Full resource management is planned
for Sprint 3; SCRUM-49 explicitly delivers creation now to exercise Sprint 1
authorization. Edit/disable operations and existing-booking policy remain
outside this task.

## Validation

Run `ruff check app tests` and `pytest` from `backend/`. API tests exercise real
JWT verification and database-role lookup with a mocked session, including
authorization failures without writes, input validation, normalization, and
transaction rollback. Set `MIGRATION_TEST_DATABASE_URL` to run the additional
creation persistence test against the migrated isolated PostgreSQL schema.
