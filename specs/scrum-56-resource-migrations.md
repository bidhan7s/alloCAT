# SCRUM-56: Resource models and migrations

Implements the database portion of the SCRUM-55 design in
`backend/app/models/resource.py`: `Category`, `Resource`, `Feature`, and the
`resource_features` association table. Import them from `app.models`.

The schema uses bigint identity keys, timezone-aware timestamps, unique category
and feature slugs, unique resource codes, and the catalog indexes from the design.
A composite foreign key enforces category/resource kind agreement and restricts
category deletion. Rooms require non-null positive capacity; equipment requires
null capacity. Operational status defaults to `operational` and also accepts
`maintenance` and `out_of_service`. Database triggers refresh `updated_at`,
including updates outside the ORM. Deleting a resource or feature removes its
association rows; reservation/allocation foreign keys still restrict deletion of
referenced resources.

## Migration ordering

```text
0001_baseline -> 0002_users -> 0003_resource_catalog -> 0002_reservations_allocations
```

The existing reservation revision referenced `resources` before any migration
created it; its tests supplied a placeholder table. This change inserts the
catalog revision before reservations and changes the reservation revision's
`down_revision`. Its upgrade/downgrade operations are otherwise unchanged.
Reservation tests now use the real catalog, with no placeholder tables.

This ordering supports fresh databases and databases at `0002_users`. An existing
database already stamped at `0002_reservations_allocations` will **not** run the
inserted revision automatically. Do not deploy this history change to such a
database: inspect its schema/data and coordinate a forward migration first.
In particular, a manually created placeholder resource table is not a supported
upgrade source. No existing application database was altered during verification.

## Local verification

From the repository root, install `backend/requirements.lock` in a virtual
environment. Point `DATABASE_URL` at a local development PostgreSQL database, then:

```powershell
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe -m alembic current
$env:MIGRATION_TEST_DATABASE_URL = $env:DATABASE_URL
.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml backend/tests -q
.venv/Scripts/python.exe -m ruff check backend alembic/versions/0003_resource_catalog.py
```

The integration tests create uniquely named schemas and remove only those schemas
afterward. The test role needs schema creation and `btree_gist` extension privileges.
Tests cover fresh upgrades, rollback/re-upgrade, catalog metadata agreement,
indexes, constraints, relationship persistence, timestamp triggers, link cleanup,
and the existing user/reservation behavior. Without `MIGRATION_TEST_DATABASE_URL`,
database tests skip instead of connecting to a default database.

Catalog seed data, APIs, and UI are outside this task.
