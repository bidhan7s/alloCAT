# Reservation service

The Reservation service checks accounts and resources through the existing backend
APIs. It owns reservation, allocation, and check-in storage; it does not read the
backend's user or resource tables. No JWT signing secret is needed here.

The existing worker also completes checked-in rooms and scheduled equipment
bookings at their end time, preserving history and releasing allocations in one
transaction. See [SCRUM-100 completion and Waitlist coordination](../specs/scrum-100-scheduled-completion-and-waitlist-claims.md)
for state rules, the matching Waitlist leave credential, and verification.

## Request flow

1. `auth.py` reads the incoming bearer token.
2. `accounts.py` forwards it to backend `GET /api/v1/users/me`. The backend verifies
   the JWT and the account's current active status; the service validates the
   returned ID and role. This happens again on every incoming request.
3. `modules/reservations/dependencies.py` supplies the verified user ID and a
   resource-lookup function to the endpoint. Booking accepts students and
   administrators; personal history requires a student.
4. `resources.py` forwards the same token to backend
   `GET /api/v1/resources/{id}`. Both calls share a client for the incoming request,
   and that client is closed afterward.
5. `modules/reservations/service.py` applies booking rules or reads owner-filtered
   history using the service's own database session.

The resource lookup validates the returned ID. Booking uses inventory status and
room/equipment kind. History uses ID, name, kind, and location, including for
inactive resources. History summaries reflect current catalog information, not
a snapshot from when the reservation was created. Each distinct resource is
looked up once per history request; an empty history needs no resource calls.

## Configuration and standalone startup

Copy `.env.example` to `.env` inside this directory if it does not already exist.
The settings are read when the process starts; restart after changing them.

| Setting | Purpose |
| --- | --- |
| `DATABASE_URL` | Dedicated Reservation-service database using `postgresql+psycopg`, one URL host, and a database name. Connection query options such as `sslmode` are allowed; fragments are rejected. |
| `BACKEND_API_URL` | HTTP(S) backend origin, such as `http://localhost:8000`; a trailing `/` is allowed. Paths such as `/api/v1`, query strings, fragments, and credentials are rejected at startup. |
| `BACKEND_TIMEOUT_SECONDS` | HTTP operation timeout; default `2`, greater than zero and at most `30`. |
| `RESERVATION_MAX_DURATION_MINUTES` | Maximum booking duration; default `120`, minimum `15`. |
| `RESERVATION_ADVANCE_DAYS` | Maximum advance booking window; default `7`. |

The example database hostname `host.docker.internal` is for a container reaching
PostgreSQL through the Windows host. When running Python directly on Windows,
use `localhost` instead. Similarly, use `http://host.docker.internal:8000` when a
standalone container must reach a backend published on the Windows host. On a
shared Compose network, the backend origin is `http://backend:8000`.

For native development, start and migrate the existing backend using the root
README. Create a separate PostgreSQL database named `allocat_reservations`, owned
by your development database user, and set the service's `DATABASE_URL` to it.
Do not point both migration histories at the same database schema: their booking
table names overlap.

From `reservation-service/`, with Python 3.12+ installed, run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002
```

This initializes an empty service database; it does not copy existing backend
bookings or perform a production cutover. The backend remains on port `8000`,
Waitlist normally uses `8001`, and this example uses `8002` for reservations.
The Reservation service's `/docs` page exposes its reservation endpoints.

Health endpoints require no authentication:

- `GET /health/live` returns `200 {"status":"ok"}` without accessing the database.
- `GET /health/ready` runs `SELECT 1` against the Reservation database and returns
  `200 {"status":"ok","database":"ok"}`. Database failures return
  `503 DATABASE_NOT_READY` with `retryable: true` and `Retry-After: 5`.

Readiness checks database connectivity, not migration completion or backend API
availability.

### Root Docker Compose startup

With the root `.env` configured as described in the root README, run
`docker compose up --build` from the repository root. The Reservation API is at
`http://localhost:8002` by default (`RESERVATION_PORT` changes the host port).
Containers use `http://reservation:8000`; Reservation reaches accounts and
resources at `http://backend:8000`. Waitlist defaults to that internal Reservation
address; remove any old `WAITLIST_RESERVATION_API_URL` override to use it.

Compose waits for `reservation-db` to pass `pg_isready`, then runs
`reservation-migrate` (`alembic upgrade head`). Only a successful exit allows the
Reservation API and worker to start. The API also waits for backend database
readiness; Waitlist waits for Reservation readiness. A migration failure blocks
startup. Fix the cause and rerun `docker compose up --build`.

Migrations run in their own job so API restarts and additional API instances do
not each attempt schema changes. Alembic applies only pending revisions; the job
can run again during a later Compose startup without rebuilding existing tables.
`docker compose restart reservation` restarts only the API. Dependency conditions
gate Compose startup; they do not automatically stop dependents after an outage.

Backend migration and demo-seed commands in the root README are still required.
This starts the Reservation service but does not copy existing booking records.

### Frontend routing and coordinated cutover

Root Compose uses `RESERVATION_ROUTING_SOURCE` for both frontend routing and the
backend's `CATALOG_AVAILABILITY_SOURCE`. The default `backend` preserves existing
booking storage. SCRUM-74 uses fresh Reservation storage: old dummy bookings are
discarded from the active flow rather than copied. Their backend rows remain, but
service-mode history and availability do not read them. There is no record importer.
Keep the default if those records still need to be served.

For a fresh development database, configure the root `.env` and signing secret
using the root README, set `RESERVATION_ROUTING_SOURCE=reservation_service`, then
run from the repository root:

```powershell
docker compose up --build -d --wait db reservation-db
docker compose run --build --rm --no-deps backend alembic upgrade head
docker compose run --rm --no-deps backend python -m app.seed
docker compose run --build --rm --no-deps waitlist alembic upgrade head
docker compose up --build -d --wait backend reservation reservation-worker waitlist frontend
```

Stop if any command fails. Backend migrations run before seeding; Waitlist has its
own migration history in the backend database. Reservation migrations run in the
Compose `reservation-migrate` job before its API/worker start. `--wait` checks
configured health checks; the frontend has none, so verify its login page yourself.
These commands do not erase volumes or reset existing databases; use a new Compose
project name (`-p YOUR_PROJECT` on every command) when you need isolated fresh data.
Choose unused host ports in `.env` if another stack is running.

For an existing local stack with disposable dummy bookings, stop incoming traffic
before changing routing:

```powershell
docker compose stop frontend waitlist reservation-worker reservation backend
```

Set `RESERVATION_ROUTING_SOURCE=reservation_service` in the root `.env`, ensure the
migrations above have completed, and rerun the final `up` command. Compose does not
switch both containers atomically. The stop is needed because old and new booking
writers must not run while catalog reads use a different source. Restarting a
container with `docker compose restart` alone does not apply changed environment.

Verify login and a fresh booking at `http://localhost:5173`, history ownership,
conflict rejection, and both catalog paths with 15-minute-aligned time filters. Direct backend booking
must return `409 RESERVATION_SERVICE_REQUIRED`; Reservation readiness is at
`http://localhost:8002/health/ready`. Waitlist should accept an entry for a slot
blocked by the new booking and reject an available slot through its direct API on
port 8001; Vite's proxy currently routes Waitlist paths to the backend, so this
does not claim Waitlist frontend routing is implemented.

Switching back uses the same stop/edit/up sequence with `backend`; it restores
legacy storage, not service bookings. Once service-mode bookings exist, keep
service routing and fix forward unless losing that new dummy history is acceptable.

With service routing enabled, `/api/v1/reservations` and its subpaths go directly
through Vite to Reservation. Other `/api` requests stay on the backend, including
login, account lookup, resource administration, and both catalog paths. The
backend calls Reservation to check catalog availability. Paths, query strings,
request bodies, and bearer tokens are forwarded unchanged; service failures do
not fall back to legacy booking storage. Keep `VITE_API_BASE_URL=/api` to use this
proxy. Vite routing serves the local development stack; a production web server
must implement equivalent rules.

With `CATALOG_AVAILABILITY_SOURCE=reservation_service`, authenticated booking
requests sent directly to the old backend return `409 RESERVATION_SERVICE_REQUIRED`
without creating legacy reservations or allocations. Clients must use the routed
application endpoint. This guard uses the same setting as catalog reads; it does
not forward requests or fall back if Reservation is unavailable. The default
`backend` mode continues to accept legacy bookings.

Native frontend development uses the targets in `frontend/.env.example`. When
running outside Compose, coordinate its routing setting with the backend's
`CATALOG_AVAILABILITY_SOURCE` and `RESERVATION_API_URL` settings yourself.

## Endpoint behavior

| Request | Result |
| --- | --- |
| `POST /api/v1/reservations` with an active student/admin token | Existing booking rules, a `201` confirmation, and ownership from the verified account. |
| `GET /api/v1/reservations` with an active student token | Only that student's history, newest start time first, with resource summaries. |
| `POST /api/v1/reservations/availability` with an active student/admin token | Checks 1-500 resource IDs for an ordered, timezone-aware interval; returns one availability flag per unique ID and the interval in UTC. |
| Missing, invalid, expired, or inactive-account token | `401` and `WWW-Authenticate: Bearer`. |
| Administrator requests personal history | `403 STUDENT_ROLE_REQUIRED`. |
| Confirmed missing resource during booking | `404 RESOURCE_NOT_FOUND`. |
| Confirmed missing resource in history | Booking remains; `resource` is `null` and `resourceId` is preserved. |
| Resource not `ACTIVE`, or overlapping booking | Existing `409` error. |
| Invalid booking fields or times | Existing `422` error. |
| Backend unavailable, unexpected response, or malformed API data | `503`, `retryable: true`, and `Retry-After: 5`. |

A `503` is no longer an unconditional placeholder. Account and resource outages
are reported as `ACCOUNT_CHECK_UNAVAILABLE` and `RESOURCE_SERVICE_UNAVAILABLE`,
respectively. Requests do not continue with an unverified account, and backend
failures are not treated as missing resources. The client may retry; the service
does not automatically replay booking requests.

The [batch availability contract](../specs/scrum-72-batch-availability.md) defines
the request and response. This read checks allocation claims, not resource
existence or booking eligibility. Database unavailability returns retryable
`503 AVAILABILITY_CHECK_UNAVAILABLE`; responses use `Cache-Control: no-store`.
Both backend catalog paths, `GET /api/v1/resources/availability` and
`GET /api/v1/resources`, can use this endpoint with
`CATALOG_AVAILABILITY_SOURCE=reservation_service`. The default is `backend`,
preserving the current app's source of truth. Keep the switch at its default until
booking writes and existing booking data are ready for a coordinated cutover.
The selected service path reports failures without falling back to backend data.

## Repeatable verification

Run the following commands from the repository root with Docker Desktop running.
Both stacks use separate project names, internal networks, no published ports,
and temporary database storage. They do not mount your development database or
inject development credentials into the applications. The example credentials
are isolated test fixtures.

### Unit, API, migration, and PostgreSQL tests

```powershell
docker compose -p allocat-reservation-tests -f reservation-service/compose.test.yml up --build --abort-on-container-exit --exit-code-from tests
```

This includes simulated backend responses, malformed data, timeouts, permissions,
ownership, missing resources, room/equipment deadlines, and database overlap and
transaction constraints. Deliberately rejected database operations can print
PostgreSQL `ERROR` messages; the test runner's final `OK` and exit code determine
whether the suite passed.

### Actual backend and Reservation-service HTTP integration

```powershell
docker compose -p allocat-reservation-integration -f reservation-service/compose.integration.yml up --build --abort-on-container-exit --exit-code-from live-tests
```

This starts the existing backend and actual Reservation service, each with a
separate temporary PostgreSQL database. It applies both migration histories,
seeds fictional backend accounts, and uses a shared test-only JWT key for the two
backend instances. Reservation instances receive no signing key. The tests in
`integration/` exercise real login, account checks, resource APIs, booking,
history, and catalog availability with no HTTP mocks or endpoint overrides.
Only this isolated stack enables `CATALOG_AVAILABILITY_SOURCE=reservation_service`;
the normal application keeps its existing default.

The live checks cover:

- Login, student booking, history, cancellation, and both catalog availability
  paths through the actual frontend Vite proxy, with service-owned booking storage.
- Simultaneous room/equipment bookings through the proxy producing one success
  and one conflict, with no legacy records, while adjacent bookings still succeed.
- Direct legacy booking requests rejected after cutover for students and admins,
  including when the backend cannot reach Reservation; proxy booking remains usable.
- Student/admin booking, student history privacy, conflicts, adjacent intervals,
  saved room/equipment deadlines, and storage ownership.
- Current resource status and deleted resources appearing correctly in history.
- Account suspension and role changes taking effect with an already-issued token.
- Missing/invalid tokens and the student-only history rule.
- Real connection failure through an additional Reservation instance configured
  with an unreachable backend; both endpoints return retryable `503` responses
  without saving bookings.
- Both catalog paths reflecting bookings, cancellation, adjacent slots, combined
  filters, equipment types, sorting, counts, and pagination across 503 resources.
- Direct batch availability authentication, response fields, and invalid input.
- A second backend with an unreachable Reservation API returning `503`, while
  no-time browsing and searches without matching candidates continue to work.

The live checks change fixtures through SQL only in their isolated test databases
to simulate account/catalog administration and inspect stored results. Application
requests themselves use the backend APIs. The live runner refuses database names
other than `backend_integration` and `reservations_integration`.

Both commands stop their containers when tests finish. To remove the stopped test
containers and networks, run:

```powershell
docker compose -p allocat-reservation-tests -f reservation-service/compose.test.yml down
docker compose -p allocat-reservation-integration -f reservation-service/compose.integration.yml down
```

Temporary database contents disappear when the database containers stop.

### Bitbucket CI

The `Reservation PostgreSQL tests and authenticated smoke` pipeline step installs
both services' pinned dependencies and runs `python reservation-service/ci/verify.py`
from the repository root. `CI_POSTGRES_URL` must select a disposable PostgreSQL
database named `reservation_ci`; the account must be able to create databases.
The runner waits for PostgreSQL, runs the service suite with database tests enabled,
then creates fresh `backend_integration` and `reservations_integration` databases.
It refuses to overwrite either database. Bitbucket discards the database service
after the step; do not run this against your development server.

The runner migrates both databases, seeds fictional backend accounts, starts the
APIs on loopback ports 8000/8002, and reuses the live authenticated booking/history
test, including conflicts, adjacent bookings, ownership, and storage boundaries.
Processes stop on success or failure; failed smoke checks print API logs. This
step does not start Vite or run the full proxy/outage integration suite above.

### Verified results

On October 30, 2026, the SCRUM-74 root-Compose rehearsal passed with fresh,
isolated databases: backend-mode booking, paused switching, service-only storage,
both catalog paths, history privacy, conflict rejection, cancellation, and direct
Waitlist availability checks. No existing booking records were imported. The CI
runner also passed 236 service tests and its authenticated smoke test locally;
the hosted Bitbucket result still needs checking after upload.

On October 20, 2026, both documented commands completed with exit code `0`:

| Suite | Result |
| --- | --- |
| Unit, API, migration, and PostgreSQL tests | 91 passed; no skips. |
| Actual backend and Reservation-service integration | 5 passed; no skips. |

On October 23, 2026, the expanded SCRUM-72 live integration suite passed all
12 checks with no skips and exit code `0`, including both catalog paths,
cancellation, multi-batch pagination, and real dependency connection failures.

The live run used the repository's actual backend and production Reservation
Dockerfiles, real backend-issued tokens, and separate PostgreSQL 16 databases.
No development data was used or changed.

### Browser booking smoke check

With Docker Desktop, Node.js/npm, and Chrome installed, run these from the root.
This uses a separate project, temporary databases, and a localhost-only frontend
port (`5183`); normal application routing and records are unchanged.

```powershell
docker compose -p allocat-reservation-browser -f reservation-service/compose.integration.yml -f reservation-service/compose.browser.yml up --build -d --wait frontend-proxy
npx --yes --package @playwright/cli playwright-cli -s=allocat-reservation-browser open http://127.0.0.1:5183/login --browser chrome
npx --yes --package @playwright/cli playwright-cli -s=allocat-reservation-browser run-code --filename reservation-service/browser/booking-flow.js
npx --yes --package @playwright/cli playwright-cli -s=allocat-reservation-browser close
docker compose -p allocat-reservation-browser -f reservation-service/compose.integration.yml -f reservation-service/compose.browser.yml down
```

The check uses fictional seeded student credentials and browser controls to sign
in, open a room, book tomorrow from 14:00 to 15:00 in browser-local time, verify
confirmation/history, and cancel. Expect `result: "PASS"`; screenshots are saved
under ignored `output/playwright/`. Run the close/down commands even if it fails.
The HTTP integration suite separately verifies catalog availability and storage.

## Remaining extraction work

The root application supports coordinated opt-in Reservation routing; the default
still uses backend booking storage. SCRUM-72 covers availability APIs and catalog integration;
its [batch availability contract](../specs/scrum-72-batch-availability.md) defines
the planned endpoint, authentication, batching, pagination, and failure behavior.
The browser smoke check covers SCRUM-73's student booking flow; SCRUM-74 verifies
fresh-data extraction and the coordinated switch above. The isolated test stacks
do not migrate development records or enable routing in the normal application.
Bitbucket now includes the Reservation suite and authenticated service smoke check;
the full frontend-proxy integration stack remains a separate verification command.
