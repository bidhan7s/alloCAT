# SCRUM-106 — Full-app hosting requirements

## Scope and evidence

This draft records the requirements for hosting the full Allocat application,
including Reservation-service booking, check-in, no-show processing, and Waitlist.
Provider comparisons and selection are deferred to the next step.

The findings below come from a source/configuration review, not an executed
deployment or test run. Verification items are proposed checks, not passing results.
Primary references are the root [Compose configuration](../docker-compose.yml),
[Reservation startup and routing notes](../reservation-service/README.md),
[worker](../reservation-service/app/worker.py), and
[frontend proxy](../frontend/proxy.ts).

## Required hosting capabilities

| Component | Requirement |
| --- | --- |
| React frontend | Serve a production build over HTTPS, with SPA fallback for direct navigation and refreshes. |
| Backend API | Run the Python/FastAPI application with access to its PostgreSQL database. |
| Reservation API | Run the Python/FastAPI application with access to Reservation storage and the Backend API. |
| Waitlist API | Run the Python/FastAPI application with access to shared backend storage, the Backend API, and the Reservation API. |
| Reservation worker | Run `python -m app.worker` continuously, independently of HTTP traffic, with automatic restart and access to Reservation storage. |
| PostgreSQL | Preserve two logical databases: backend/shared Waitlist storage and separate Reservation storage. |
| Migration jobs | Run Backend, Waitlist, and Reservation migrations before their dependent application traffic or worker processing. |

The two logical databases may share a managed PostgreSQL server if permissions,
isolation, capacity, and plan limits permit it. They do not inherently require two
separate database servers. PostgreSQL must support the migrations' `btree_gist`
extension and exclusion constraints; an arbitrary SQL database is not a substitute.
The current no-show worker does not require Redis or a message broker.

Hosting must also provide:

- Durable database storage across application restarts and redeployments, plus a
  usable backup and recovery path.
- HTTPS ingress, service-to-service networking, and explicit routing for each API.
- Private configuration for database credentials and the Backend JWT signing
  secret, which must contain at least 32 random bytes.
- Logs, process status, restart visibility, and a way to monitor API, database,
  and worker failures.
- Enough memory, CPU, database connections, storage, and network allowance for
  all running processes. Numeric sizing remains to be measured under representative
  load; it is not established by this review.

For a free plan, eligibility checks must cover idle sleep, support for continuous
background workers, monthly compute allowances, database suspension or expiration,
storage and connection quotas, and outbound networking. A frontend-only free host
does not satisfy the full stack. Sleeping compute cannot be assumed to meet timely
no-show processing, even when it eventually catches up.

## Current deployment and monitoring gaps

- The [frontend Dockerfile](../frontend/Dockerfile) starts Vite's development
  server. Production static hosting needs `npm run build` output and replacement
  API routing; Vite's development proxy is not part of the built frontend.
- The [Backend Dockerfile](../backend/Dockerfile) starts Uvicorn with `--reload`.
  A production start command should omit development reload behavior. Root
  Backend migrations currently arrive through Compose bind mounts; a standalone
  release/migration job must package the root `alembic/` and `alembic.ini` files.
- Booking writes and catalog availability must switch together to Reservation
  service mode. The default Compose routing remains `backend`, while the worker
  reads Reservation storage. Existing backend bookings are not imported by the
  documented cutover.
- Compose gates Reservation API/worker startup on successful Reservation
  migrations. Backend and Waitlist migrations remain separate commands. A hosting
  deployment must preserve this ordering without assuming Compose is supported.
- Only the worker currently has `restart: unless-stopped` in root Compose.
  Production restart behavior must be configured for the other long-running
  services too. Compose startup dependencies do not supervise later outages.
- The worker polls every 30 seconds and catches processing failures for later
  retries. It logs errors but has no successful-pass heartbeat, processing-lag
  metric, or configured health check. A running process may still fail every pass.

## What we can verify locally before deployment

Use isolated test databases and volumes for lifecycle and outage checks. Do not
reset shared development data to perform these checks.

| Check | Evidence to collect |
| --- | --- |
| Production packaging | Frontend build and service-image build results; confirm required migration files are present and production start commands work. |
| Routing and configuration | Exercise the intended production proxy/static-server setup locally, including direct SPA navigation, API paths, allowed origins, and synchronized Reservation routing. |
| Migrations and database features | Apply all three migration histories against fresh PostgreSQL storage, compare current revisions with their heads, and exercise real app reads/writes and overlap constraints. |
| Full application flow | Login, browse, book, reject overlaps, check in, cancel, and join/view/leave a waitlist through the frontend and service boundaries. |
| No-show processing | Observe a test booking become `NO_SHOW` after its deadline, release its allocation, and allow rebooking. Measure delay against the agreed 60-second processing tolerance after the full 15-minute grace period. |
| Worker correctness and recovery | Confirm timely check-ins are preserved, repeated passes do not duplicate transitions, and a restarted worker catches eligible bookings missed while stopped. |
| Database recovery | Simulate an outage in the isolated stack, observe readiness failures and worker errors, restore the database, and confirm processing resumes. |
| Persistence | Restart/recreate application and database containers while retaining volumes, then verify saved records remain. This establishes local volume behavior only. |
| Load and connection usage | Measure memory, CPU, database connections, and processing lag with representative traffic and overdue-booking volume to establish a capacity baseline. |

Run the existing frontend/API checks and real PostgreSQL integration suites,
including worker restart, migration, overlap, and check-in race coverage. Configure
`MIGRATION_TEST_DATABASE_URL` as required: database-dependent tests may otherwise
be skipped. Record the tested commit, commands, results, and skip counts rather
than treating a unit-only pass as database verification.

## What requires a deployed trial

Local success establishes application behavior in the tested environment. It does
not establish a host's free-plan lifecycle, networking, quotas, or persistence.

| Trial | Evidence to collect |
| --- | --- |
| Idle operation | Leave the deployment without browser traffic long enough to cross the plan's documented idle threshold; verify APIs, worker, and databases remain usable. Record cold starts or suspension. |
| Independent worker operation | Let a test reservation expire without browser activity and verify no-show release within tolerance. Check processing progress, not just process status. |
| Platform restarts and redeployment | Restart/redeploy services, confirm automatic recovery, and check that migrations and application startup remain correctly ordered. |
| Hosted database persistence | Confirm records survive application redeployment and supported database restart operations. Establish retention/expiration policy and test backup restoration in isolated storage. |
| Real networking and HTTPS | Verify certificates, production frontend routes, service URLs, credentials, database TLS requirements, and authenticated calls between services. |
| Free-plan capacity and longevity | Compare observed resource usage with actual quotas and billing-period allowances; check for database expiration, suspension, and quota-driven shutdown. A short trial cannot prove indefinite availability. |
| Monitoring and alerts | Exercise an API outage, database outage, and stalled/stopped worker; confirm each is detected and an alert reaches the intended destination. |

## How to tell whether services keep running

| Signal | What it proves | What it does not prove |
| --- | --- | --- |
| Each API's `/health/live` | That API process can answer a request. | Database access, worker progress, or other service availability. |
| Each API's `/health/ready` | The configured database answers a query. | Migration completion, required tables/permissions, other API dependencies, or worker progress. |
| PostgreSQL `pg_isready` | PostgreSQL accepts connections. | Application authentication, schema readiness, successful writes, or durable records. |
| Worker process status/restarts | The process exists and whether the platform has restarted it. | Successful processing or acceptable processing delay. |
| Worker progress and overdue backlog | Whether passes succeed and eligible work is processed on time. | Long-term host availability beyond the observation period. |

Continuous monitoring should include API readiness, platform restart/error signals,
a worker last-successful-pass timestamp, and the age of eligible overdue work.
Alert when eligible reservations remain unprocessed beyond the agreed tolerance;
do not use absence of error logs as evidence of success. Heartbeat and lag reporting
are proposed additions, not existing capabilities. An end-to-end test reservation
can demonstrate processing during a trial, but does not replace ongoing monitoring.

Deployment readiness requires recorded local check results and a concrete plan for
the deployed trial. A claim that the full app stays running on a free host requires
trial evidence as well as verified plan terms; this draft makes no such claim.
