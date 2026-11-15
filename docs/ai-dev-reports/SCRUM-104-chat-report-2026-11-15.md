# SCRUM-104 Chat Report

- Student: Bidhan Paudel
- Student ID: fuo14
- Date: 2026-11-15
- Assignment: SCRUM-104

## Summary

Across 14 substantive Student task prompts, two external page-snapshot entries, and 13 completed AI replies, the session packaged the SCRUM-104 stack from Nginx routing through Docker images, Compose services, an optional HTTPS ingress, and a deployment guide. The Student repeatedly constrained edits to one file or service at a time, required disposable test storage, and decided the old demo bookings would not be imported. An anonymous stack smoke run passed; two authenticated test-harness attempts failed on test input and filtering assumptions before a third fresh project passed registration, role-gated resource creation, booking, history, and availability. A later header test corrected the HTTPS-to-gateway `X-Forwarded-Proto` path, while public DNS, trusted TLS, host capacity, ARM64, and restart recovery remained unverified.

Transcript provenance: Student prompts and completed final AI replies appear in observed order. The two external page events are labeled Student-provided material, not witnessed AI replies. Long code and documentation diffs are replaced by explicit omission markers; intermediate tool commentary is indexed in the evidence appendix rather than reconstructed as separate turns. The final AI reply to the report request had not yet occurred. No generated credential or bearer token value is reproduced.

## Conversation

### STUDENT
On the SCRUM-104 branch, inspect `frontend/proxy.ts`, the API route prefixes, and the new `frontend/nginx.conf`. Make the next small change **only in `frontend/nginx.conf`**: route public reservation requests to the Reservation service, waitlist requests to the Waitlist service, and other public API requests to Backend. Block `/api/v1/internal` and its subpaths from public access. Preserve request paths and forwarding headers.

Explain why the generic API route must not expose internal endpoints and how this routing replaces Vite’s development proxy. Validate the Nginx configuration if Docker is available; otherwise state exactly what could not be tested. Show the diff. Don’t commit or push.

Our team decided the old bookings belonged to demo accounts and **will not be imported**. Do not delete records or run the legacy import as part of this step.

### AI
Added [frontend/nginx.conf](/Users/bidhanpaudel/Desktop/allocat/frontend/nginx.conf). It routes reservations to Reservation, both Waitlist API prefixes to Waitlist, and other public `/api` requests to Backend. Exact and subpath matches keep similarly named routes out of the wrong service. `proxy_pass` has no URI suffix, so request paths and query strings are preserved; Nginx also forwards the host and client forwarding headers.

The generic `/api/` route must block `/api/v1/internal` first: Backend has service-only endpoints under that prefix, and a public catchall would otherwise make them reachable through the frontend. This config provides the production web server routing that Vite’s development proxy performs locally. The current frontend Dockerfile still starts Vite; this step only adds the Nginx config.

**Validation:** `nginx -t` passed in an ephemeral `nginx:alpine` container. I did not run a live routing test. No records were deleted, no legacy import was run, and nothing was committed or pushed.

[Code diff omitted from this export; it added the 52-line `frontend/nginx.conf`.]

### STUDENT
[Student-provided external page metadata; not a witnessed AI reply.]
<external_codex_apps_open_page>{"page_id":null}</external_codex_apps_open_page>

### STUDENT
[Student-provided external page snapshot; not a witnessed AI reply.]
<external_codex_apps_selected_page_part_1_of_1>Companion Page snapshot part 1 of 1:
{"page_id":null,"document_view":null}</external_codex_apps_selected_page_part_1_of_1>

### STUDENT
On the SCRUM-104 branch, add only `frontend/Dockerfile.production`. Build the React app with `npm ci` and `npm run build`, setting `VITE_API_BASE_URL=/api`. In the runtime stage, serve `dist/` with Nginx and the existing `frontend/nginx.conf` on port 80. Keep the development Dockerfile unchanged.

Explain why the production image serves built files instead of running Vite’s development server. Build the image, run `nginx -t` inside it, and check the compiled bundle for localhost **API targets** and credential values. Show the diff and exact results. Do not run an import or delete demo records. Do not commit, push, or write the curiosity report.

### AI
Added only [frontend/Dockerfile.production](/Users/bidhanpaudel/Desktop/allocat/frontend/Dockerfile.production). The development Dockerfile is unchanged. The production image builds the React app with `VITE_API_BASE_URL=/api`, then serves `dist/` and the existing Nginx config on port 80. Vite’s server is for development; production needs only the built static files and Nginx.

**Exact results:** The image build passed (`tsc -b && vite build`; 116 modules transformed). `nginx -t` passed inside the built image. The compiled files contain `"/api"` and **no localhost API target**. One `http://localhost` string remains in React Router’s URL fallback; it is not an API target. The credential pattern found six password labels or validation messages, no credential values; no PEM private key or JWT shaped value matched. The repository’s demo password literal was absent from the compiled JavaScript.

[Code diff omitted from this export; it added the 12-line `frontend/Dockerfile.production`.]

No import, record deletion, commit, push, or curiosity report.

### STUDENT
Inspect `backend/Dockerfile` and the Backend Alembic files. Add only `backend/Dockerfile.production`: include the application and migration files, run Uvicorn without `--reload`, and bake in no secrets or demo data. Build the image and verify its startup command and migration files are present. Show the diff and results. Do not change Compose, delete records, run imports, commit, or push. Tell me when this change is ready to group with the production Compose work in the **second commit**.

### AI
Added only [backend/Dockerfile.production](/Users/bidhanpaudel/Desktop/allocat/backend/Dockerfile.production). It includes the Backend application and Alembic migration files, requires the database URL at runtime, omits the demo seed module, and starts Uvicorn without `--reload`.

**Verification:** The image built successfully. Its command is `["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]`. The image contains `alembic.ini`, `env.py`, `script.py.mako`, and all four migration files (`0001_baseline`, `0002_reservations_allocations`, `0002_users`, `0003_resource_catalog`). `alembic heads` returned `0002_reservations_allocations (head)`. The image has no `.env` files or demo seed module, and the development database credential was absent from `/app`. No migration was run.

[Code diff omitted from this export; it added the 74-line `backend/Dockerfile.production`.]

This change is **ready to group with the production Compose work in the second commit**. I did not change Compose, delete records, run imports, commit, or push.

### STUDENT
> On SCRUM-104, inspect the existing Compose file and all three services’ migration setup. Add a standalone `compose.production.yml` with only the two PostgreSQL services, their distinct persistent volumes, the required migration jobs, and Backend using `backend/Dockerfile.production`. Require credentials from environment variables; publish no database or Backend ports and use no source bind mounts. Do not start the stack yet.
>
> Explain why database health must precede migrations and why a healthy database does not prove migrations finished. Validate the Compose configuration using dummy environment values without printing credentials. Show the diff and results. Do not import or delete the old demo records, commit, or push. Keep this file and `backend/Dockerfile.production` for the **second grouped commit** after the remaining services and gateway are added and checked.

### AI
Added [compose.production.yml](/Users/bidhanpaudel/Desktop/allocat/compose.production.yml) with two PostgreSQL services and separate persistent volumes, three migration jobs, and Backend built from `backend/Dockerfile.production`. Credentials are required through environment variables. The file publishes no database or Backend ports and has no source bind mounts.

A database must accept connections before a migration can run. Passing `pg_isready` only shows that PostgreSQL is accepting connections; it does not show that the schema is current. Compose therefore gates Backend on successful migration job completion. Backend and Waitlist migrations run in sequence because they share the Backend database.

**Validation:** `docker compose config` passed with dummy values. Structural checks confirmed six expected services, distinct database volumes, no published ports or bind mounts, and the migration dependencies. Omitting `POSTGRES_PASSWORD` was rejected. No stack was started.

[Code diff omitted from this export; it added the 91-line `compose.production.yml` at that step.]

This file and `backend/Dockerfile.production` remain uncommitted for the **second grouped commit**, after the remaining services and gateway are added and checked. No imports, record deletions, commits, or pushes were performed.

### STUDENT
In `compose.production.yml`, add only the `reservation` service using its existing production Dockerfile. Supply its database URL, Backend service URL, and required internal tokens from the environment. Keep it private: no published port or bind mount. Start it only after `reservation-migrate` completes successfully and Backend is healthy; add its `/health/ready` health check.

Explain why both dependencies matter and what the health check does **not** prove. Validate Compose with dummy values, show only this step’s diff, and do not start the stack yet. The old demo bookings will not be imported; do not delete records or run import code. Do not commit or push.

### AI
Added only the `reservation` service to [compose.production.yml](/Users/bidhanpaudel/Desktop/allocat/compose.production.yml). It uses the existing Reservation Dockerfile, requires its database URL and internal tokens from the environment, and has no published port or bind mount.

The completed migration dependency ensures Reservation’s schema is applied before startup. Backend’s healthy dependency ensures its database backed API is ready for Reservation’s account and resource calls. Reservation’s `/health/ready` check runs `SELECT 1` against its database; it does **not** prove that Backend or Waitlist calls work, or that an end-to-end booking succeeds.

**Validation:** Compose configuration passed with dummy values. Checks confirmed both dependencies, the health check, and no Reservation port or mount. Omitting `WAITLIST_INTERNAL_TOKEN` was rejected. The stack was not started.

[Code diff omitted from this export; it added only the `reservation` service block.]

No demo bookings were imported or deleted; nothing was committed or pushed.

### STUDENT
Add only the `waitlist` service to `compose.production.yml` using its existing Dockerfile. Give it the **Backend database URL** because Waitlist owns tables in that shared database, plus its Backend and Reservation service URLs and required internal token. Set production mode. Keep it private with no published port or bind mount.

Gate startup on `waitlist-migrate` completing and on Backend and Reservation being healthy. Add its `/health/ready` check. Explain why Waitlist uses the Backend database and confirm the dependencies have no cycle. Validate Compose with dummy values and show this step’s diff. Do not start the stack, import or delete demo records, commit, or push.

### AI
Added only the `waitlist` service to [compose.production.yml](/Users/bidhanpaudel/Desktop/allocat/compose.production.yml). Waitlist uses the **Backend database URL** because its tables live in that shared database under a separate migration history.

Compose validation passed with dummy values. The service has no published port or bind mount, and waits for `waitlist-migrate` to finish and for Backend and Reservation to be healthy. A dependency graph check found **no cycle** across all eight services. The `/health/ready` check tests Waitlist’s database connection.

[Code diff omitted from this export; it added only the `waitlist` service block.]

The stack was not started. No demo records were imported or deleted, and nothing was committed or pushed.

### STUDENT
Add only `reservation-worker` to `compose.production.yml` using the Reservation image and `python -m app.worker`. Supply its Reservation database URL, Backend and Waitlist URLs, and required internal tokens. Keep it private with no port or bind mount. Start it after Reservation and Waitlist are healthy, and set a restart policy for process failure.

Explain how a restarted worker finds overdue bookings from the persistent database, and why a restart policy alone does not prove the no-show timing requirement. Validate Compose and its dependency graph with dummy values. Show this step’s diff. Do not start the stack, import or delete demo records, commit, or push.

### AI
Added only `reservation-worker` to [compose.production.yml](/Users/bidhanpaudel/Desktop/allocat/compose.production.yml). It uses the same Reservation Dockerfile and environment, runs `python -m app.worker`, waits for Reservation and Waitlist to be healthy, and restarts on process failure. It has no published port or bind mount.

On startup, the worker immediately queries Reservation’s persistent database for confirmed bookings whose stored check-in deadlines have passed. It repeats that pass every 30 seconds, so a restart does not lose the overdue list. The restart policy alone does **not** prove the agreed no-show timing: the host could be down, database calls could fail while the worker stays running, or processing could take too long. That timing needs a running-stack measurement.

**Validation:** Compose passed with dummy values. Checks confirmed the worker command, matching Reservation image recipe and environment, startup gates, restart policy, privacy settings, and an acyclic graph across nine services. The stack was not started.

[Code diff omitted from this export; it added only the `reservation-worker` service block.]

No stack startup, import, record deletion, commit, or push was performed.

### STUDENT
Add only the public `gateway` service to `compose.production.yml`, building `frontend/Dockerfile.production`. Publish its port 80 on a configurable local host port, and wait for Backend, Reservation, and Waitlist to be healthy. Give the gateway no database credentials, internal tokens, or bind mounts. Confirm it is the **only** service with a published port.

Explain why browser API calls can use same-origin `/api` through the gateway and why the APIs and databases need no public ports. Validate Compose and the dependency graph with dummy values, then show this step’s diff. This is a local HTTP package; do not claim public HTTPS is ready. Do not start the stack, import or delete demo records, commit, or push.

### AI
Added only `gateway` to [compose.production.yml](/Users/bidhanpaudel/Desktop/allocat/compose.production.yml). It builds `frontend/Dockerfile.production`, waits for Backend, Reservation, and Waitlist to be healthy, and publishes container port 80 on configurable **loopback** port `GATEWAY_PORT` (default `8080`). It has no environment credentials, internal tokens, or bind mounts.

The built React app calls `/api` on the same origin that serves its files. Gateway Nginx forwards those calls to the APIs over the Compose network, so the APIs and databases need no public ports. This is a **local HTTP** package; public HTTPS has not been configured or verified.

**Validation:** Compose passed with dummy values. Gateway was the **only** service with a published port (`127.0.0.1:18080 → 80` in the check). The dependency graph was acyclic across all ten services. The stack was not started.

[Code diff omitted from this export; it added only the `gateway` service block.]

No stack startup, demo record import or deletion, commit, or push was performed.

### STUDENT
Run `compose.production.yml` in a uniquely named temporary Compose project with disposable, generated test credentials and fresh project-scoped volumes. Build and start the stack; do not seed or import the old demo records.

Verify all three migrations complete, Backend/Reservation/Waitlist become healthy, and the worker stays running. Through the loopback gateway, check `/login`, a direct refresh of `/my-reservations`, public API routing, and that `/api/v1/internal` plus a subpath return 404. Record exact results and failures. Explain what these checks prove and what they cannot prove about authenticated flows or public HTTPS.

Tear down **only that temporary project and its volumes** even if a check fails. Show any required fix and its diff. Do not commit or push. If the checks pass, tell me whether `compose.production.yml` is ready for commit three.

### AI
The disposable project `allocat104-380c5ca119` **passed** the smoke checks using generated credentials and fresh project volumes.

| Check | Exact result |
|---|---|
| Backend, Waitlist, Reservation migrations | Each exited `0` |
| Backend, Reservation, Waitlist | Each `running`, health `healthy` |
| Reservation worker | `running`, exit `0` |
| Direct GET `/login` and `/my-reservations` | Both `200`, serving the SPA HTML |
| GET `/api/v1/users/me`, `/api/v1/reservations`, `/api/v1/waitlists`, `/api/v1/waitlist/me` | Each `401 AUTHENTICATION_REQUIRED` |
| GET `/api/v1/internal` and `/api/v1/internal/users/1` | Both `404` |
| Failures | None |

These checks establish that the fresh stack builds, migrations finish, services become ready, the worker starts, and anonymous requests reach the loopback gateway. The direct refresh check establishes that Nginx serves the SPA entry page at `/my-reservations`; it does not test browser rendering. No account was created or logged in, so authenticated booking, history, and role flows remain unverified. The package uses loopback HTTP; **public HTTPS is not configured or proven**.

Teardown succeeded: the temporary project has **zero remaining containers and zero remaining volumes**. No demo records were seeded, imported, or deleted.

**Fix and diff from this run:** none; no repository files changed during the run. The gateway addition from the previous step remains the pending change in `compose.production.yml`. With these checks passing, **`compose.production.yml` is ready for commit three**. I did not commit or push.

### STUDENT
Inspect the latest SCRUM-106 hosting decision and the SCRUM-104 production stack. Prepare an **optional HTTPS ingress configuration** for the eventual validated host, without changing the working loopback HTTP setup. Require the hostname and certificate setup at deployment time; keep Backend, Reservation, Waitlist, worker, and databases private. Validate the configuration locally and state which DNS, certificate, and host checks remain unverified.

Explain why local HTTP smoke results do not prove public HTTPS. Show the diff. Do not import or delete old demo records, commit, or push. Tell me when this HTTPS group is ready for commit four.

### AI
Added an optional HTTPS overlay: [compose.https.yml](/Users/bidhanpaudel/Desktop/allocat/compose.https.yml) and [https/nginx.conf.template](/Users/bidhanpaudel/Desktop/allocat/https/nginx.conf.template). The base loopback HTTP stack is unchanged. The overlay requires `PUBLIC_HOSTNAME`, `TLS_CERT_PATH`, and `TLS_KEY_PATH` at deployment; only the ingress exposes public ports 80 and 443. APIs, worker, and databases remain private.

**Local validation passed:** both base and overlaid Compose configurations parsed; omitting any of the three HTTPS variables was rejected. The certificate and key mounts are read-only and cannot create missing host files. `nginx -t` passed with a temporary self-signed certificate and dummy hostname.

SCRUM-106 still identifies **no validated host**. DNS control and resolution, a reachable public IP and permitted ports, a hostname-matching trusted certificate and renewal process, and the host’s capacity and restart behavior remain unverified. The earlier loopback HTTP smoke test exercised neither a public network path nor a TLS handshake, so it cannot establish public HTTPS.

[Code diffs omitted from this export; they added `compose.https.yml` and `https/nginx.conf.template`.]

The **optional HTTPS group is ready for commit four**, with deployment still gated on the checks above. No import, deletion, commit, or push was performed.

### STUDENT
Trace `X-Forwarded-Proto` through `https/nginx.conf.template` and `frontend/nginx.conf`. Make the smallest configuration change so Backend, Reservation, and Waitlist receive `https` through HTTPS ingress and `http` through the direct loopback gateway. The public ingress must overwrite any client-supplied forwarding header.

Validate both Nginx configurations and, using disposable containers, test the header received by an upstream for both paths. Show the diff and exact results. Keep the existing demo records untouched. Do not commit or push

### AI
The ingress already overwrote client supplied `X-Forwarded-Proto` with `https`, but the gateway then replaced it with its HTTP `$scheme`. The gateway now uses a **private port 81** for ingress and sets the upstream scheme by listener port. Its published loopback port 80 always sends `http`, even if a local client supplies `https`.

**Validation:** Both Nginx configurations passed `nginx -t`. Disposable upstream containers received these exact headers:

| Upstream route | Direct gateway, client sent `https` | HTTPS ingress, client sent `http` |
|---|---|---|
| Backend `/api/v1/users/me` | `http` | `https` |
| Reservation `/api/v1/reservations` | `http` | `https` |
| Waitlist `/api/v1/waitlists` | `http` | `https` |
| Waitlist `/api/v1/waitlist/me` | `http` | `https` |

All header checks passed. The test used a temporary self-signed certificate; it does not validate public HTTPS. **Zero test containers and zero test networks remain.**

[Code diff omitted from this export; it changed the gateway listener/proto mapping and ingress upstream port.]

Demo records were untouched. Nothing was committed or pushed.

### STUDENT
Use a uniquely named disposable Compose project with generated credentials and fresh volumes. Start `compose.production.yml` with `--build`. Through the loopback gateway only, register or log in a test student, create a test resource using the required role, book it, and confirm the booking appears in My Reservations and affects availability. Record exact responses and any failure. Tear down that project and its volumes afterward. Do not touch existing project data, run the legacy import, change code, commit, or push. If a step is blocked, report where and why instead of claiming the flow passed.

### AI
The authenticated flow **passed** in the third fresh Compose project. Every HTTP request used its loopback gateway. Because there is no public administrator creation endpoint, I provisioned a test administrator with the trusted command inside that disposable project only.

| Request or step | Exact result |
|---|---|
| Student registration | `201`, user `2`, role `student` |
| Student and admin login | Both `200`, `tokenType=bearer` (tokens redacted) |
| Student resource creation attempt | `403 FORBIDDEN` |
| Admin room creation | `201`, resource `1`, `ROOM`, `ACTIVE` |
| Timed catalog before booking | `200`, resource `1`, `isAvailable=true` |
| Student booking | `201`, booking `1`, user `2`, resource `1`, `CONFIRMED`, `2026-11-16T01:15:00Z`–`02:15:00Z` |
| My Reservations | `200`, one item containing booking `1` |
| Timed catalog and availability endpoint after booking | Both `200`, resource `1`, `isAvailable=false` |

Two earlier disposable runs stopped at **test harness inputs**, and each was torn down: the first used an email domain rejected by validation; the second omitted `availableOnly=false`, so the default filter omitted the booked room. The final run used an accepted test email and explicitly requested unavailable resources. No application failure was observed in that run.

All three temporary projects reported **zero remaining containers and volumes** after teardown. The repository is clean; existing project data and demo records were untouched. I ran no legacy import, changed no code, and did not commit or push.

### STUDENT
Add one SCRUM-104 deployment guide under `docs/`. Use the actual `compose.production.yml` and optional `compose.https.yml` as the source of truth. Document the required environment variable names without values, the local loopback startup command, migration and worker startup order, persistent volumes, the optional HTTPS command, and how to stop the stack without deleting volumes. Record the smoke-test results: anonymous routing, internal-route blocking, and the authenticated booking/history/availability flow. Clearly mark public DNS, trusted TLS, certificate renewal, host capacity, ARM64, and restart recovery as unverified; refer to the SCRUM-106 hosting decision. Do not claim a public deployment, change code, touch existing data, commit, or push. Show the diff and check Markdown links and whitespace

### AI
Added [SCRUM-104-deployment-guide.md](/Users/bidhanpaudel/Desktop/allocat/docs/SCRUM-104-deployment-guide.md). It documents the required variable names without values, local and optional HTTPS commands, migration and worker order, persistent volumes, smoke results, and the unverified SCRUM-106 hosting checks. It does not claim a public deployment.

**Checks:** All 4 Markdown links resolve; `git diff --check` passed with no whitespace errors. Because `.gitignore` ignores new files directly under `docs/`, I marked this file **intent-to-add** so its diff is visible. Its contents are not staged. No code or existing data changed; no commit or push was made.

[Documentation diff omitted from this export; it added the 120-line guide.]

### STUDENT
In this current chat, create the SCRUM-104 curiosity report using `.github/skills/curiosity-report/SKILL.md`, then create a separate chat report following the SCRUM-103 format. Use Bidhan Paudel, student ID `fuo14`, assignment SCRUM-104, and today’s date. Preserve actual Student and AI turns in order; label pasted outside results as student-provided, and mark unrecoverable wording instead of inventing it. Include the failed harness attempts, successful local smoke checks, HTTPS header correction, and unverified public-host limits. Do not grade, change product code, commit, or push. Show both files and validate their formatting.

### AI
[Unavailable: this final AI reply had not yet occurred when the reports were created.]

## Observed verification and limits

| # | Command / action | Observed result |
|---|---|---|
| 1 | Inspect `frontend/proxy.ts`, route prefixes, and Nginx configuration | Identified Reservation, plural and singular Waitlist, Backend, and internal route boundaries. |
| 2 | `docker run ... nginx:alpine nginx -t` for the public gateway | Syntax check passed after Docker socket access was granted. |
| 3 | `docker build -f frontend/Dockerfile.production ... frontend`; `nginx -t` inside image | React build passed; 116 modules transformed; Nginx syntax passed. Bundle had `/api`, no localhost API target, and no detected credential value. |
| 4 | `docker build -f backend/Dockerfile.production ... .`; image inspection | Build passed; command was Uvicorn without reload; four migration files and Alembic config present; no demo seed or development database credential in `/app`. |
| 5 | `docker compose ... config` with dummy values after each service addition | Base and incremental production configurations parsed; dependencies remained acyclic; private services had no published ports. |
| 6 | Disposable project `allocat104-380c5ca119`: `docker compose ... up --build -d --wait` | Three migration jobs exited 0; Backend, Reservation, Waitlist healthy; worker running. `/login` and `/my-reservations` returned 200 HTML; anonymous API calls returned 401; internal root and subpath returned 404. |
| 7 | `docker compose ... down --volumes --remove-orphans` for that project | Exit 0; zero project containers and volumes remained. |
| 8 | `docker compose ... config` for optional HTTPS overlay; Nginx test with temporary self-signed certificate | Overlay parsed; hostname and certificate path variables were required; both Nginx syntax checks passed locally. Public DNS and trusted certificate were not tested. |
| 9 | Disposable upstream echo containers for direct gateway and HTTPS ingress | Backend, Reservation, and both Waitlist paths received `http` directly and `https` through ingress, even when the client supplied the opposite header; all test containers and network removed. |
| 10 | First authenticated disposable project `allocat-auth-8f2367e5a7` | Stack started, but test administrator provisioning rejected an `example.test` email; project and volumes removed. |
| 11 | Second authenticated disposable project `allocat-auth-da4ead8a15` | Registration, student/admin login, role denial, admin resource creation, booking, and history passed; the after-booking catalog assertion failed because default `availableOnly=true` omitted the booked room. Project and volumes removed. |
| 12 | Third authenticated disposable project `allocat-auth-f09691363f` with `availableOnly=false` | Full flow passed: student registration 201, logins 200, student resource creation 403, admin room creation 201, booking 201, history 200, catalog and availability changed from true to false. Project and volumes removed. |
| 13 | Create `docs/SCRUM-104-deployment-guide.md`; check Markdown links and `git diff --check` | Four links resolved; no trailing whitespace or Git diff whitespace errors. `git add -N -f` marked this ignored docs file intent-to-add without staging its contents. |

No live legacy import, demo-record deletion, public deployment, or public HTTPS verification occurred. No product code was changed while creating these reports. The final AI reply to this reporting request is unavailable at report creation time.
