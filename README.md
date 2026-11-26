# Allocat

> Find and reserve shared campus rooms and equipment, with database protection against double booking.

![Allocat logo](images/alloCAT-logo.jpg)

Built by Team Enceladus for **CS3398 Software Engineering, Texas State University, Fall 2026**.

**[Live Demo — open Allocat in your browser](https://suggestions-investigate-opinion-sufficient.trycloudflare.com/login)** — no installation required. Register or sign in to use the application. The login page returned HTTP 200 when checked on November 25, 2026. This temporary demo URL can change if the tunnel restarts.

**Sprint 1:** September 21–October 2, 2026. **Sprint 2:** October 14–30, 2026. **Sprint 3 (final):** November 9–20, 2026, with phone-verification evidence recorded November 21. Contributions for all five team members are listed by sprint. The team's final demo branch is `dev`.

[Bitbucket repository](https://bitbucket.org/cs3398-enceladus-f26/allocat) · [Jira board](https://cs3398-enceladus-f26.atlassian.net/jira/software/projects/SCRUM/boards/1) · [Final demo branch: dev](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/dev/) · [Sprint 1 demo branch: main](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/main/)

## Table of Contents

- [Our Team](#our-team)
- [Project Overview](#project-overview)
- [Sprint 1 Features](#sprint-1-features)
- [Technologies](#technologies)
- [Repository Structure](#repository-structure)
- [Setup and Running](#setup-and-running)
- [Sprint 1 Demo](#sprint-1-demo)
- [Sprint 1 Contributions](#sprint-1-contributions)
- [Sprint 1 Burn-Up Chart](#sprint-1-burn-up-chart)
- [Next Steps for Sprint 2](#next-steps-for-sprint-2)
- [Sprint 2 Contributions](#sprint-2-contributions)
- [Sprint 2 Burn-Up Chart](#sprint-2-burn-up-chart)
- [Next Steps for Sprint 3](#next-steps-for-sprint-3)
- [Sprint 2 Waitlist Demo](#sprint-2-waitlist-demo)
- [Sprint 3 Contributions](#sprint-3-contributions)
- [Sprint 3 Final Demo](#sprint-3-final-demo)
- [Final Sprint Closeout](#final-sprint-closeout)
- [Testing and CI](#testing-and-ci)

## Our Team

- Niraj Bhattarai
- Puspa Raj Bhattarai
- Abinash Ghimire
- Bidhan Paudel
- Kritagya Shrestha

## Project Overview

Allocat is a web application for students who need access to limited campus resources, such as study rooms, meeting rooms, laptops, projectors, and cameras. Students can browse a simulated campus catalog, filter resources to match their needs, and reserve an available time. Administrators have a separate permission level for restricted operations.

Campus resources can remain unused when reservation holders fail to arrive, even while other students are waiting. The wider project aims to recover that unused time through QR check-in, a 15-minute grace period, automatic no-show release, and waitlists. Sprint 1 establishes the authentication, catalog, and booking foundation for those later workflows.

The application uses a FastAPI backend for accounts and resources, separate Reservation and Waitlist services, a React frontend, and PostgreSQL. Both services ask the backend to validate bearer tokens and resolve current account status and role. All demo accounts and catalog data are fictional; the project does not depend on university production systems.

## Sprint 1 Features

| Story                     | Jira story                                                             | Implemented behavior                                                                                                              |
| ------------------------- | ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| 1 — Authentication        | [SCRUM-7](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-7)   | Student registration, login, JWT authentication, current-user lookup, and frontend sign-out.                                      |
| 2 — Role-based access     | [SCRUM-43](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-43) | Shared backend permission checks, protected React routes, role-aware navigation, and an administrator-only resource-creation API. |
| 3 — Catalog and demo data | [SCRUM-50](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-50) | Paginated catalog and resource detail pages, plus repeatable simulated account and resource seeding.                              |
| 4 — Filtering             | [SCRUM-6](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-6)   | Combined category, room capacity, features, equipment type, and time-window availability filters.                                 |
| 5 — Reservations          | [SCRUM-23](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-23) | Authenticated reservation creation, time validation, confirmation, and overlap rejection backed by PostgreSQL.                    |

Booking defaults are **15–120 minutes**, with a start time in the future and no more than **7 days ahead**. Only resources with status `ACTIVE` can be booked. Reservation ownership comes from the authenticated account. Intervals use `[start, end)`, so one booking may begin exactly when another ends.

The booking service creates a reservation and its resource allocation in one transaction. PostgreSQL's exclusion constraint on unreleased allocations is the final protection against overlapping bookings, including simultaneous requests.

Frontend sessions are held in memory: reloading the page, signing out, or token expiration ends the frontend session. Public registration creates students only. The administrator resource-management page is currently a protected placeholder; resource creation is available through the API.

For the historical Sprint 1 scope, QR check-in, no-show release, personal reservation management, and waitlists were future work. Sprint 2 implementation PRs for those features are now merged into `dev`; the feature and contribution sections labelled Sprint 1 describe the earlier release. Automated waitlist offers, notifications, equipment pickup/return, and utilization analytics are not included in the completed Sprint 2 tasks documented below.

## Technologies

| Technology                         | Purpose                                             |
| ---------------------------------- | --------------------------------------------------- |
| React 19, TypeScript, React Router | Frontend pages, routing, and typed components       |
| Vite 7, Tailwind CSS 4             | Development server, production build, and styling   |
| TanStack Query                     | Catalog requests, caching, and server state         |
| Python 3.12, FastAPI, Pydantic     | Backend, Reservation, and Waitlist APIs, validation, and configuration |
| SQLAlchemy 2, Psycopg              | Database models, queries, and transactions          |
| PostgreSQL 16                      | Persistent data and reservation overlap constraints |
| Alembic                            | Versioned database schema migrations                |
| PyJWT, Argon2id                    | Access-token authentication and password hashing    |
| Faker                              | Repeatable fictional demo data                      |
| Docker and Docker Compose          | Local frontend, backend, Reservation, Waitlist, worker, and databases |
| Pytest, Vitest, Testing Library    | Backend, frontend, and integration tests            |
| Ruff, ESLint, TypeScript compiler  | Lint and type checks                                |
| Bitbucket and Bitbucket Pipelines  | Source control and automated checks                 |
| Jira                               | Stories, task tracking, and sprint reports          |

## Repository Structure

```text
allocat/
  backend/
    app/
      main.py           FastAPI application
      api/              Shared router wiring
      core/             Settings, database, health, and permissions
      models/           Resource, reservation, and allocation models
      modules/          Authentication, users, resources, and reservations
      seed.py           Repeatable demo account and catalog fixtures
    tests/              Backend unit, API, migration, and PostgreSQL tests
    requirements.lock   Pinned Python dependencies
    Dockerfile
  reservation-service/
    app/                Booking, check-in, offers, notifications, and scheduled worker
    alembic/            Service-owned booking, offer, and notification migrations
    tests/              Unit, API, migration, and PostgreSQL tests
    integration/        Live service and frontend proxy tests
    browser/            Browser smoke checks
    ci/                 Real PostgreSQL and authenticated HTTP verifier
    README.md           Service startup, routing, and verification
  waitlist/
    app/                Waitlist APIs, queue selection, and offer coordination
    alembic/            Service-owned waitlist migrations
    tests/              Validation, ownership, queue, and concurrency tests
    requirements.lock   Pinned Python dependencies
    Dockerfile
    .env.example        Standalone service environment template
  frontend/
    src/
      features/         Authentication, catalog, booking, camera, offers, and notifications
      components/       Shared application shell and components
      lib/              Shared frontend helpers
    package.json        Frontend dependencies and check scripts
    Dockerfile
  alembic/
    versions/           Database migrations
  specs/                Committed task deliverables and API contracts
  docs/                 Deployment/cutover guides and AI session reports
  ci/                   Shared database migration checks
  https/                Optional HTTPS proxy configuration
  images/               Project logo and sprint review evidence
  alembic.ini
  docker-compose.yml
  compose.production.yml
  compose.https.yml
  bitbucket-pipelines.yml
  .env.example
  README.md
```

Source code is grouped by service, with tests and migrations beside their owning service. Team-facing contracts and verification records are under `specs/`; deployment/cutover guides and AI reports are under `docs/`; images are under `images/`. Root Compose, migration, and pipeline configuration files coordinate the services. This service-based layout serves the rubric's organization requirement without needing one shared `src/` directory. Local caches and review output are not application source and should not be included in the submission.

## Setup and Running

### Docker Compose

Install Docker Desktop with Compose and run commands from the repository root. Docker supplies the Python and Node.js runtimes.

Copy `.env.example` to `.env`, `backend/.env.example` to `backend/.env`, and `frontend/.env.example` to `frontend/.env` if those local files do not already exist. Generate a random signing secret with:

```powershell
docker compose run --rm --no-deps backend python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set `JWT_SECRET` in the root `.env` to the generated value. Also set it in `backend/.env` for native backend development. The backend requires at least 32 bytes; keep environment files private.

Start the stack:

```powershell
docker compose up --build
```

In a second terminal at the repository root, apply migrations and seed the demo data:

```powershell
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend python -m app.seed
```

| Service                       | Default URL                                                              |
| ----------------------------- | ------------------------------------------------------------------------ |
| Application                   | [http://localhost:5173](http://localhost:5173)                           |
| Backend API                   | [http://localhost:8000](http://localhost:8000)                           |
| Interactive API documentation | [http://localhost:8000/docs](http://localhost:8000/docs)                 |
| Liveness                      | [http://localhost:8000/health/live](http://localhost:8000/health/live)   |
| Database readiness            | [http://localhost:8000/health/ready](http://localhost:8000/health/ready) |
| Waitlist service              | [http://localhost:8001](http://localhost:8001)                           |
| Waitlist liveness             | [http://localhost:8001/health/live](http://localhost:8001/health/live) |
| Waitlist database readiness   | [http://localhost:8001/health/ready](http://localhost:8001/health/ready) |

Vite proxies `/api/v1/waitlists` requests to the Waitlist service. The student
**My Waitlists** page supports joining, leaving, and viewing positions; see
[SCRUM-83 controls and native proxy settings](specs/scrum-83-waitlist-controls.md).
Other `/api` requests go to the backend by default. Root Compose's
`RESERVATION_ROUTING_SOURCE=reservation_service` switches reservation requests and
catalog availability together. SCRUM-74 starts with fresh Reservation storage and
does not copy old dummy bookings. See [Reservation routing and startup](reservation-service/README.md#frontend-routing-and-coordinated-cutover)
for migration order, paused switching, and verification.
Stop the stack with `docker compose down`; the database volume is retained.

To start only the Waitlist service and its dependencies in Compose, run `docker compose up --build db backend waitlist` from the repository root. For standalone development, copy `waitlist/.env.example` to `waitlist/.env`, install `waitlist/requirements.lock`, and run `uvicorn app.main:app --host 0.0.0.0 --port 8001` from `waitlist/`. `WAITLIST_DATABASE_URL` must point to PostgreSQL and `WAITLIST_BACKEND_API_URL` to the backend origin. The authenticated `GET /api/v1/waitlist/me` endpoint demonstrates the account check; every request forwards its bearer token to backend `GET /api/v1/users/me`. The backend owns token validation and active-account checking, and the Waitlist service requires the returned role to be `student`. Backend outages or unusable responses return a retryable `503` with `Retry-After`; no JWT signing secret is copied into the Waitlist service.

The [SCRUM-82 waitlist API contract](specs/scrum-82-waitlist-endpoints.md) documents authenticated join, personal list with positions, and leave endpoints. Joining also requires the Reservation HTTP service and the configured `WAITLIST_RESERVATION_API_URL`; see the contract for native and Compose connection settings.

For databases created before the Sprint 1 resource-schema corrections, read [the existing-database migration notes](specs/scrum-56-resource-migrations.md#migration-ordering-and-existing-databases). An `alembic upgrade head` alone does not convert a database that already applied the older versions of those edited migrations.

### Demo Accounts and Data

The seed command creates **20 students, 2 administrators, and 30 resources** across six categories: individual study rooms, group study rooms, meeting rooms, laptops, projectors, and cameras. Each category includes active, maintenance, disabled, and retired examples. Room records have capacity; equipment records have an equipment type.

| Account        | Email                              | Local demo password           |
| -------------- | ---------------------------------- | ----------------------------- |
| Student        | `demo.student01@example.com`       | `Allocat demo password 2026!` |
| Second student | `demo.student02@example.com`       | `Allocat demo password 2026!` |
| Administrator  | `demo.administrator01@example.com` | `Allocat demo password 2026!` |

These credentials are for fictional local fixtures only. Rerunning the seed restores the reserved fixture fields and passwords, preserves IDs and existing reservations, and leaves unrelated records untouched. The default Faker seed is `57`; the command accepts development/test environments only.

The seed currently creates accounts and catalog resources, **not reservations**. Create a booking through the application to demonstrate occupied time-window filtering and conflict handling.

### Native Development

Use Node.js 22+ for the frontend and Python 3.12+ for the backend. Start PostgreSQL with `docker compose up db`. In a Python virtual environment, install `backend/requirements.lock`, then run `python -m alembic upgrade head` from the root. From `backend/`, run `python -m app.seed` and `uvicorn app.main:app --reload`. In a separate terminal under `frontend/`, run `npm ci` and `npm run dev`. Configure local database and JWT settings in the environment files before starting the backend.

## Sprint 1 Demo

The team demos the integrated **`main` branch**. Authentication, permissions, catalog, filters, and reservations run together in one application.

1. Sign in with the seeded student account, or register a new student.
2. Browse `/resources` and apply category, capacity, feature, or equipment-type filters.
3. Open an active resource's detail page and choose **Reserve Room** or **Reserve Equipment**.
4. Select a future slot within the next 7 days, lasting 15–120 minutes. Use 15-minute increments for the catalog time filter.
5. Submit the reservation and show the confirmation.
6. Attempt the same resource and overlapping interval again, optionally using the second student account. Show the conflict message and blocking interval.
7. Return to the catalog and filter for that interval to show time-specific availability.
8. Sign out. If demonstrating roles, show that a student cannot access `/admin/resources`; use API documentation for the implemented administrator-only resource-creation endpoint.

The live demo shows overlap rejection. The automated PostgreSQL tests exercise simultaneous booking attempts and adjacent intervals.

## Sprint 1 Contributions

### Kritagya Shrestha - Reservations and Conflict Prevention

> I defined the booking rules and API responses, built the reservation and allocation database foundation, implemented authenticated booking creation, connected the reservation form to the application, and added validation tests. These changes support the student flow from selecting a resource to receiving a confirmed reservation or a clear conflict response.

All five tasks below are **Done in Jira**, have retained task-named branches, and have their deliverables integrated into `main`. Their estimates total **10 hours**.

#### [SCRUM-37 — Define reservation rules and API responses](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-37)

- **Branch:** `SCRUM-37-define-reservation-rules` ([Bitbucket](https://bitbucket.org/cs3398-enceladus-f26/allocat/branch/SCRUM-37-define-reservation-rules))
- **Commit:** [Reservation rules and API contract](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/b7d0a299ed1d3ca3fd33a3ab0e04e90159fc2e08)
- **Integration:** Included in `main`.
- **Deliverables:** `specs/reservation-rules.md`.
- **Key contributions:** Defined booking eligibility, duration and advance limits, half-open intervals, validation order, error responses, and concurrency acceptance criteria.

#### [SCRUM-38 — Create the reservation database model](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-38)

- **Branch:** `SCRUM-38-create-the-reservation-database` ([Bitbucket](https://bitbucket.org/cs3398-enceladus-f26/allocat/branch/SCRUM-38-create-the-reservation-database))
- **Commit:** [Reservation database model, migration, and tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/6e7d7fab8265fab1ed1cd86d45a0d2099f239f13)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/models/reservation.py`, `backend/app/models/allocation.py`, `alembic/versions/0002_reservations_allocations.py`, and `backend/tests/test_reservation_model.py`.
- **Key contributions:** Created reservation and allocation models, the database migration, and model tests. Added database protection against overlapping unreleased allocations while allowing adjacent bookings and bookings for separate resources.

#### [SCRUM-39 — Implement booking creation](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-39)

- **Branch:** `SCRUM-39-implement-booking-creation` ([Bitbucket](https://bitbucket.org/cs3398-enceladus-f26/allocat/branch/SCRUM-39-implement-booking-creation))
- **Commit:** [Authenticated reservation creation](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/7312385d5fcc83301520af50b248b3d59a423354)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/reservations/router.py`, `backend/app/modules/reservations/service.py`, and `backend/tests/test_reservation_creation.py`.
- **Key contributions:** Implemented the authenticated reservation endpoint, request schemas, error responses, and booking service. Derived reservation ownership from the signed-in user, validated the resource and time interval, and saved the booking and allocation in one transaction. Added tests for booking rules and concurrent conflicts.

#### [SCRUM-40 — Build the reservation form](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-40)

- **Branch:** `SCRUM-40-build-the-reservation-form` ([Bitbucket](https://bitbucket.org/cs3398-enceladus-f26/allocat/branch/SCRUM-40-build-the-reservation-form))
- **Commit:** [Reservation form integration](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/feb289ceb3ed136181da77d96438df19810bf6cf)
- **Integration:** Included in `main`.
- **Deliverables:** `frontend/src/features/reservations/ReservationPage.tsx`, `frontend/src/features/reservations/ReservationForm.tsx`, and `frontend/src/components/AppShell.tsx`.
- **Key contributions:** Built the reservation page and form with time-selection validation and API integration. Added the shared application shell and authentication-session bridge needed to submit bookings from the signed-in interface. Displayed confirmation, validation errors, and conflicts with the taken time slot.

#### [SCRUM-41 — Write validation and database tests](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-41)

- **Branch:** `SCRUM-41-write-validation-and-database` ([Bitbucket](https://bitbucket.org/cs3398-enceladus-f26/allocat/branch/SCRUM-41-write-validation-and-database))
- **Commit:** [Backend and frontend validation tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/2a74bfd96be7565bef7cd107dca228040bfcf388)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/tests/conftest.py`, `backend/tests/test_reservation_validation.py`, and `frontend/src/features/reservations/validation.test.ts`.
- **Key contributions:** Added shared PostgreSQL fixtures, backend validation tests, and 14 frontend time-selection tests. Covered validation precedence, duration and advance-window boundaries, HTTP error responses, and frontend date/time handling. These complement the database conflict tests from SCRUM-38 and SCRUM-39.

#### Next Steps for Sprint 2 — Join and Leave Waitlists

> As a student, I would like to join a resource waitlist so that I can be considered when my requested time becomes available.

- Define waitlist eligibility, FIFO ordering, and duplicate-entry rules; create the waitlist models and Alembic migrations.
- Implement authenticated join, view, and leave endpoints with ownership checks, then build React controls showing active entries and current positions.
- Add unit/API tests for ordering, duplicate rejection, ownership, and leaving; verify that leaving removes future consideration and updates positions.

### Niraj Bhattarai - User Authentication

> I designed and implemented user authentication, including the user database model, registration and login APIs, JWT authentication, React authentication forms, session handling, and automated tests. I also established the initial project foundation and development setup.

#### [SCRUM-12 — Design authentication forms, validation, and API contracts](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-12)

- **Branch:** `SCRUM-12-design-authentication-forms-val`
- **Commit:** [Define authentication forms and API contracts](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/69f4dd737284a0f667a8d53abef1bd4b860918aa)
- **Integration:** Included in `main`.
- **Deliverables:** `specs/authentication-design.md`.
- **Key contributions:** Defined registration and login form behavior, input validation, API request and response formats, error responses, and session behavior.

#### [SCRUM-13 — Create user model and Alembic migration](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-13)

- **Branch:** `SCRUM-13-create-user-model-and-alembic-m`
- **Commit:** [Add user model and migration](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/6118974ff9a2340a4b3c67cb905aad240acf4441)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/users/models.py`, `alembic/versions/0002_users.py`, `backend/tests/test_user_migration.py`.
- **Key contributions:** Created the user database structure for account information, password hashes, roles, account status, and timestamps. Added database constraints and migration tests.

#### [SCRUM-14 — Implement registration, login, and JWT authentication](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-14)

- **Branch:** `SCRUM-14-implement-registration-login-an`
- **Commit:** [Implement registration, login, and JWT authentication](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/d8e03a258b27248c063c5b6e1cc03c310e572524)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/auth/router.py`, `service.py`, `repository.py`, `security.py`, `dependencies.py`, `validation.py`, `schemas.py`, and `errors.py`.
- **Key contributions:** Implemented registration, login, Argon2id password hashing, 30-minute JWT access tokens, and protected current-user lookup. Public registration creates student accounts. Authentication validates the token and loads the current active user from the database.

#### [SCRUM-15 — Build React authentication UI and authentication context](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-15)

- **Branch:** `SCRUM-15-build-react-authentication-ui-a`
- **Commit:** [Implement React authentication UI and auth context](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/208c4038cbd949d2a9cc777be4a244ac289be08d)
- **Integration:** Included in `main`.
- **Deliverables:** `frontend/src/features/auth/AuthForm.tsx`, `AuthProvider.tsx`, `context.ts`, `api.ts`, `validation.ts`, `types.ts`, and `auth.test.tsx`; `backend/app/modules/auth/seed_admin.py`; `backend/tests/test_seed_admin.py`; `specs/scrum-15-authentication-ui.md`.
- **Key contributions:** Built registration and login forms with validation, loading indicators, and error messages. Added shared authentication state, authenticated API requests, sign-out, and session-expiration handling. Created a manual first-administrator setup command and supporting tests.

#### [SCRUM-16 — Write authentication unit and API tests](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-16)

- **Branch:** `SCRUM-16-write-authentication-unit-and-a`
- **Commits:** [Service and security unit tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/1c0f047f2cc7b27829fd343afe145cf912ac06a0), [API and protected-endpoint tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/efdc8aabfc8fa8195f6a0f2ce2c1d158a5f81bd7), [PostgreSQL integration tests and documentation](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/d7da83c7c83d01c6714d9e76d58bddd5c7ecc9e7).
- **Integration:** Included in `main`.
- **Deliverables:** `backend/tests/test_auth_service.py`, `backend/tests/test_auth_security.py`, `backend/tests/test_auth_api.py`, and `backend/tests/test_auth_integration.py`.
- **Key contributions:** Added tests for registration, duplicate email handling, password verification, JWT validation, login failures, and protected endpoint access. Added PostgreSQL integration tests to verify authentication against the real database and migrations.

#### Additional Contributions

- **Initial project foundation:** Established the React and FastAPI application structure, Docker development setup, health endpoints, and Bitbucket Pipelines configuration. [Commit](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/9aff7c9ad40e486294178514fe2708ecf104a1b6).
- **Database integration:** Integrated user and reservation migration tests to verify that shared database changes worked together. [Commit](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/7c3af342c162883717b3eba5849742d3eeab6f70).

#### Next Steps for Sprint 2 — Record Equipment Pickup and Return

> As a staff member using an administrator account, I would like to record equipment pickup and return so that borrowed items are accurately tracked.

- Implement equipment pickup recording so staff using administrator accounts can mark reserved equipment as picked up.
- Implement equipment return recording so staff can mark borrowed items as returned and keep their status accurate.
- Add administrator-only access checks and automated tests to verify that pickup and return records update correctly.

### Puspa Bhattarai - Role-Based Access and Permissions

> Defined the permissions matrix, implemented shared backend role checks and administrator-only resource creation, protected React routes, and added role-aware navigation. Added automated tests for role assignment, forbidden actions, and attempted privilege escalation.

All five tasks below are **Done in Jira**, have retained task-named branches, and have their deliverables integrated into `main`. Their estimates total **10 hours**.

#### [SCRUM-47 — Define a permissions matrix for students, administrators, and unauthenticated users](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-47)

- **Branch:** `SCRUM-47-define-a-permissions-matrix-for`
- **Commit:** [Add permissions matrix specification](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/0e6412bfcc87d3eb3721dc8f3bdf3fde3d3829a8)
- **Integration:** Included in `main`.
- **Deliverables:** `specs/permissions-matrix.md`.
- **Key contributions:** Defined access rules for public pages, student features, administrator operations, and private records. Documented student-only public registration, backend-controlled roles, ownership checks, and authentication and permission error responses.

#### [SCRUM-48 — Implement shared backend role-checking dependencies](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-48)

- **Branch:** `SCRUM-48-implement-shared-backend-role-c`
- **Commit:** [Add shared role checks and permission tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/11337b762ff21228daed737adbd08454893bb457)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/auth/dependencies.py`, `backend/tests/test_permissions.py`, `specs/SCRUM-48-role-dependencies.md`.
- **Key contributions:** Added reusable `require_roles`, `require_student`, and `require_administrator` dependencies. Enforced permissions using the authenticated user's current database role, returned `403` for disallowed roles, and added permission tests and integration documentation.

#### [SCRUM-49 — Add the documented administrator-only resource-creation endpoint with permission checks](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-49)

- **Branch:** `SCRUM-49-add-the-documented-administrato`
- **Commit:** [Implement administrator-only resource creation](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/63e776f766bcf07ebf798b3d2cdc93c949a3ba5b)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/resources/creation_router.py`, `backend/app/modules/resources/creation_schemas.py`, `backend/app/modules/resources/creation_repository.py`, `backend/app/modules/resources/creation_errors.py`, `backend/tests/test_resource_creation.py`, `specs/SCRUM-49-resource-creation.md`.
- **Key contributions:** Implemented `POST /api/v1/resources` with administrator-only access, room and equipment validation, database persistence, and consistent error responses. Added tests for denied access, resource validation, transaction rollback, and permission revocation after an administrator's role changes.

#### [SCRUM-51 — Implement protected React routes and role-aware navigation](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-51)

- **Branch:** `SCRUM-51-implement-protected-react-route`
- **Commit:** [Integrate protected React routes and role-aware navigation](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/b7abe0263bbb4c7c6757bfbc762e8871dfd2117f)
- **Integration:** Included in `main`.
- **Deliverables:** `frontend/src/features/auth/RequireAccess.tsx`, `frontend/src/features/auth/AccountNavigation.tsx`, `frontend/src/features/auth/returnTo.ts`, `frontend/src/features/auth/access.test.tsx`, `frontend/src/App.tsx`, `frontend/src/components/AppShell.tsx`, `frontend/src/features/auth/AuthForm.tsx`, `frontend/src/features/auth/AuthProvider.tsx`.
- **Key contributions:** Protected application routes, redirected unauthenticated users to login, and sent users with insufficient permissions to the forbidden page. Added role-aware navigation, safe return paths after authentication, and synchronized session invalidation for expired or signed-out sessions.

#### [SCRUM-52 — Write unit/API tests for role assignment, forbidden actions, and attempted privilege escalation](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-52)

- **Branch:** `SCRUM-52-write-unit-api-tests-for-role-a`
- **Commit:** [Add role assignment and privilege escalation tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/1cbfef82956df63c5d6329a423e3fab54dbc2205)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/tests/test_permissions.py`, `backend/tests/test_role_assignment.py`, `backend/tests/test_role_security_api.py`.
- **Key contributions:** Added 64 unit/API test cases for student role assignment, forbidden actions, forged tokens, client-supplied roles, self-promotion attempts, and access revocation. Added PostgreSQL integration tests for persisted student roles and rejection of resource creation after administrator demotion.

#### Next Steps for Sprint 2 — Check In to Room Reservations

> As a student, I would like to check in using a room’s QR code so that the system recognizes that I am using my reservation.

- Define QR contents, the agreed check-in window and deadline boundary, and validation rules; add check-in persistence through an Alembic migration and generate simulated room QR codes.
- Implement authenticated check-in with reservation ownership, room, eligibility, and time checks, then build the React scanning interaction and result display.
- Add unit/API tests for valid scans, invalid and wrong-room codes, ownership, and deadline boundaries; verify that accepted scans record a timestamp and repeated scans do not create duplicates.

### Bidhan Paudel - Resource Filtering and Availability

> I designed and implemented Allocat’s resource filtering and availability features, built the React filter panel, and added search and availability tests.

#### [SCRUM-17 — Design Resource Filter Behavior and Availability API](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-17)

- **Branch:** `SCRUM-17-design-resource-filter-behavior`
- **Commit:** [Define resource filtering and availability API](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/5eb661d97f6240b27aca90b6a88a086bb28d04fb)
- **Integration:** Included in `main`.
- **Deliverables:** `specs/resource-filter-behavior-and-availability-api.md`.
- **Key contributions:** Documented filter inputs, combined-filter behavior, time-range validation, and the availability API contract.

#### [SCRUM-18 — Implement Category, Capacity, and Feature Filtering](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-18)

- **Branch:** `SCRUM-18-implement-category-capacity-and`
- **Commit:** [Implement category, capacity, and feature filters](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/17951c1d047d1cac860ebaf9807bf186f4119141)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/resources/catalog.py`, `backend/app/modules/resources/router.py`, `backend/tests/test_resource_filters.py`.
- **Key contributions:** Added backend filtering for category, minimum capacity, and requested features, with filter tests.

#### [SCRUM-19 — Implement Time-Window Availability Filtering](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-19)

- **Branch:** `SCRUM-19-implement-time-window-availability-Filtering`
- **Commits:** [Implement allocation conflict filtering](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/dd6f2680d50327e9f5fa732a3eeb7ed9fb0d4ed3), [test time-window availability filtering](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/9bc1da72b7a6343bd03509653845b2cfb487df1b)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/resources/catalog.py`, `backend/app/modules/resources/router.py`, `backend/tests/test_resource_filters.py`.
- **Key contributions:** Added availability filtering against overlapping, unreleased allocations and tests for time-window behavior.

#### [SCRUM-20 — Build React Resource Filter Panel](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-20)

- **Branch:** `SCRUM-20-build-react-resource-filter-pan`
- **Commit:** [Build React resource filter panel](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/85bd7cc600c33ce8375117b5095300917643d804)
- **Integration:** Included in `main`.
- **Deliverables:** `frontend/src/features/resources/ResourceCatalog.tsx`, `frontend/src/features/resources/api.ts`, `frontend/src/features/resources/time.ts`, `frontend/src/styles.css`.
- **Key contributions:** Built catalog filters for category, capacity, features, and availability time; connected them to the authenticated API and added responsive styling and error handling.

#### [SCRUM-22 — Test Resource Search and Filtering](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-22)

- **Branch:** `SCRUM-22-test-resource-search-and-filter`
- **Commit:** [Add resource search and filtering tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/84dd8d64f4bf7918f2947c0001180e43b1712cf1)
- **Integration:** Included in `main`.
- **Deliverables:** `backend/tests/test_resource_filters.py`, `backend/tests/test_resource_filter_integration.py`, `frontend/src/features/resources/ResourceCatalog.test.tsx`.
- **Key contributions:** Added tests for combined filters, clearing filters, empty results, and overlapping, adjacent, and released allocations.

#### Next Steps for Sprint 2 — View and Cancel Personal Reservations

> As a student, I would like to view and cancel my reservations so that I can manage my bookings and release time slots I no longer need.

- Define the My Reservations page fields, cancellation eligibility rules, and confirmation and error behavior.
- Implement owner-only reservation listing and cancellation APIs, then connect the React page. Preserve cancelled records and release their time slots.
- Add unit and integration tests for reservation privacy, invalid cancellation attempts, cancelled-record history, and rebooking a released slot.

### Abinash Ghimire - Resource Catalog and Demo Data

> Designed the resource catalog, implemented resource models and migrations, added repeatable demo data, connected catalog and detail pages to backend APIs, and wrote resource contract tests.

#### [SCRUM-55 — Design resource/category schemas, catalog cards, and detail-page layouts](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-55)

- **Branch:** `SCRUM-55-design-resource-catalog`
- **Commit:** [Add resource and category design](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/ab03535c83384f47c494d8a89fc6af5e2e4f6d0f)
- **Integration:** Included in `main`.
- **Deliverables:** `specs/scrum-55-resource-category-design.md`.
- **Key contributions:** Documented proposed schemas, relationships, indexes, catalog card layouts, detail-page content, and loading, error, and empty states. The proposal was later superseded by the implemented SCRUM-56 database contract.

#### [SCRUM-56 — Create resource models and Alembic migrations](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-56)

- **Branch:** `SCRUM-56-create-resource-models-and-alembic-migrations`; follow-up: `SCRUM-56-update-resource-status`
- **Commits:** [Create resource models and migrations](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/d8ab406895fa4909c549055450e95c5394c0094f), [Align resource, reservation, and allocation code](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/e7dec3145f52f8d66d02d48578a6eb64f8a9f2aa).
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/models/resource.py`, `alembic/versions/0003_resource_catalog.py`, `backend/tests/test_resource_migration.py`, `specs/scrum-56-resource-migrations.md`.
- **Key contributions:** Implemented resource persistence, database constraints, indexes, timestamp triggers, and migration tests. Aligned the implementation with the reviewed schema, including room/equipment fields, uppercase inventory states, and reservation/allocation safeguards. Documented limitations for databases that had already applied earlier migration versions.

#### [SCRUM-57 — Implement repeatable simulated account, category, and resource seeding](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-57)

- **Branch:** `SCRUM-57-implement-repeatable-simulated-`
- **Commit:** [Integrate repeatable demo seeding and resource contract tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/f33a703aac7e7d37e97ec6f9b44d850af18f5757)
- **Integration:** Included in `main` through the shared SCRUM-57/SCRUM-59 squash commit.
- **Deliverables:** `backend/app/seed.py`, `backend/tests/test_seed.py`, `backend/requirements.lock`, `README.md`.
- **Key contributions:** Created deterministic fixtures for 20 students, two administrators, and 30 resources across six categories. Made reruns preserve fixture IDs, existing reservations, and unrelated records. Added rollback, concurrency, environment, and repeatability checks, plus setup instructions.

#### [SCRUM-58 — Implement list/detail endpoints and connect the React catalog and detail pages](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-58)

- **Branch:** `SCRUM-58-implement-list-detail-endpoints`
- **Commits:** [Add browsing schemas and repository](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/ce3abb73f4bdc74b4b1f473108f0ade071d08321), [Integrate resource browsing APIs and React pages](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/ad4cc86a46623c87aa10711e656e0aa23968afc7).
- **Integration:** Included in `main`.
- **Deliverables:** `backend/app/modules/resources/browse_repository.py`, `backend/app/modules/resources/browse_schemas.py`, `backend/app/modules/resources/browse_service.py`, `backend/app/modules/resources/browse_router.py`, `frontend/src/features/resources/BrowseCatalogPage.tsx`, `frontend/src/features/resources/BrowseDetailPage.tsx`, `frontend/src/features/resources/browse.test.tsx`.
- **Key contributions:** Implemented authenticated, paginated resource listing and detail APIs, reusing existing filtering and availability logic. Connected React pages through TanStack Query, preserved catalog filters during navigation, and added loading, retry, missing-resource, and booking-action states.

#### [SCRUM-59 — Write unit/API tests for seeded data, resource fields, and missing resources](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-59)

- **Branch:** `SCRUM-59-write-unit-api-tests-for-seeded`
- **Commit:** [Integrate seeded resource and API contract tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/f33a703aac7e7d37e97ec6f9b44d850af18f5757)
- **Integration:** Included in `main` through the shared SCRUM-57/SCRUM-59 squash commit.
- **Deliverables:** `backend/tests/test_resource_contract.py`.
- **Key contributions:** Added tests for required and kind-specific resource fields, persisted list/detail responses, seeded catalog data, inactive-resource visibility, empty catalogs, and missing or deleted resources returning the expected 404 response.

#### Additional Contributions

- Authored a broader PostgreSQL database schema proposal covering catalog, reservation, waitlist, and equipment-custody relationships and constraints. [Database schema design commit](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/fc2d4953d5c8c9da1d2b0685e36336cd8f97517e).

#### Next Steps for Sprint 2 — Automatically Release No-Show Reservations

> As a student, I would like unused reservations to be released after the check-in deadline so that resources become available to others.

- Define no-show transitions, deadline behavior, and eligibility queries using the full 15-minute grace period and the confirmed 60-second processing tolerance; agree on how check-in and release compete at the deadline.
- Implement the scheduled worker and atomic no-show transition, preserving history across retries and releasing allocations; display no-show status and make released slots bookable.
- Add controlled-clock unit tests and PostgreSQL integration tests for deadline boundaries, retries, and check-in races; verify that timely check-ins remain protected and repeated processing neither duplicates transitions nor changes recorded history.

## Sprint 1 Burn-Up Chart

![Sprint 1 burn-up chart, September 21–October 2, captured October 6, 2026](images/sprint-1-burn-up.png)

The team estimated **50 hours**, with **10 hours per member**, using Jira's “Story point estimate” field. The chart therefore labels these estimates as story points. Completed work rises throughout the sprint, with a larger cluster of completions near the planned end.

## Next Steps for Sprint 2

- Let students view and cancel their reservations, releasing their resource allocations atomically.
- Add authenticated room QR check-in and enforce the check-in window.
- Release unchecked-in reservations after the full 15-minute grace period, within the following 60 seconds, preserving a distinct no-show outcome.
- Add waitlists and automatic offers to the next eligible student when a resource becomes available.
- Track administrator-recorded equipment pickup and return.
- Add in-app reservation confirmations, waitlist offers, and check-in-deadline reminders.

## Sprint 2 Contributions

All 25 tasks below are **Done in Jira**, with task branches, commits, and merged pull requests into `dev`. The commits are grouped by task and follow the work's dependencies: service storage and APIs before frontend integration and final regression tests.

### Niraj Bhattarai - Reservation Service

> I created the separate Reservation service, connected account and resource APIs, updated catalog availability, and configured service startup, routing, and integration tests.

#### [SCRUM-70 — Create the Reservation service and move booking storage](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-70)

- **Branch:** `SCRUM-70-create-the-reservation-service-`
- **Commit:** [Create Reservation storage and booking API](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/c73f5366ab988ee4df5ef1bba003bef0d6972295)
- **Pull requests:** [#10](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/10) and [#11](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/11) — merged into `dev`.
- **Deliverables:** `reservation-service/app/models/reservation.py`, `reservation-service/app/models/allocation.py`, `reservation-service/alembic/versions/0001_reservation_storage.py`.
- **Key contributions:** Created the standalone Reservation service, its models and migrations, and the booking API. Retained booking validation and PostgreSQL overlap protection, with migration and booking tests.

#### [SCRUM-71 — Integrate authentication and resource APIs](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-71)

- **Branch:** `SCRUM-71-integrate-authentication-and-re`
- **Commit:** [Connect authentication and resource APIs](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/7b345c4566a4a4db579f0444b6408d654a317b62)
- **Pull request:** [#16](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/16) — merged into `dev`.
- **Deliverables:** `reservation-service/app/accounts.py`, `reservation-service/app/auth.py`, `reservation-service/app/resources.py`.
- **Key contributions:** Connected account verification and resource lookups through backend APIs. Applied current account status and permissions to booking and history requests, with retryable errors when required services are unavailable.

#### [SCRUM-72 — Add availability APIs and reconnect catalog queries](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-72)

- **Branch:** `SCRUM-72-add-availability-apis-and-recon`
- **Commit:** [Add batch availability and catalog integration](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/b96b31b2b986ab46ffb71d598488484f24eb8159)
- **Pull request:** [#21](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/21) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/availability.py`, `backend/app/modules/resources/availability_client.py`, `specs/scrum-72-batch-availability.md`.
- **Key contributions:** Added batch availability checks and connected both catalog paths to Reservation-service data. Preserved filters, sorting, counts, and pagination while avoiding one request per resource.

#### [SCRUM-73 — Configure service startup and frontend routing](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-73)

- **Branch:** `SCRUM-73-configure-service-startup-and-f`
- **Commit:** [Configure service startup and routing](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/c62a5ee12270ffab6d0f6ee96bdc1584c7f653ab)
- **Pull request:** [#33](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/33) — merged into `dev`.
- **Deliverables:** `docker-compose.yml`, `frontend/proxy.ts`, `reservation-service/app/core/health.py`.
- **Key contributions:** Added Reservation health checks, Compose startup, and frontend routing. Coordinated booking writes and catalog availability so both use the selected reservation storage.

#### [SCRUM-74 — Verify extraction and document service startup](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-74)

- **Branch:** `SCRUM-74-verify-extraction-and-document-`
- **Commit:** [Verify service integration and document startup](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/96f8f6a20b9a5ecdf501034746d22794c8d91bb0)
- **Pull request:** [#34](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/34) — merged into `dev`.
- **Deliverables:** `reservation-service/integration/test_frontend_routing.py`, `reservation-service/ci/verify.py`, `reservation-service/README.md`.
- **Key contributions:** Added concurrent booking and routing checks, blocked legacy booking writes after switching services, and added service tests to CI. Documented startup and the fresh-data demo switch; existing backend bookings are not copied into the service.

### Bidhan Paudel - No-Show Recovery

> I implemented automatic release of unused room reservations, added the scheduled worker, and tested deadline handling, retries, restart recovery, and released-slot availability.

#### [SCRUM-75 — Find room reservations past the check-in deadline](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-75)

- **Branch:** `SCRUM-75-find-room-reservations-past-the`
- **Commit:** [Find overdue room reservations](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/65ecf01175df363980c0a0f9685653fd3109a3ac)
- **Pull request:** [#12](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/12) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/overdue.py`, `reservation-service/tests/test_service.py`.
- **Key contributions:** Added a query for unchecked-in confirmed rooms at or past their stored deadline. Tested that equipment, checked-in, cancelled, and already-processed reservations are excluded.

#### [SCRUM-76 — Implement atomic no-show release](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-76)

- **Branch:** `SCRUM-76-implement-atomic-no-show-releas`
- **Commit:** [Release no-shows atomically](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/49a36b0871b52346705ac1be0f3ad48f6d5fb180)
- **Pull request:** [#19](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/19) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/no_show.py`, `reservation-service/tests/test_service.py`.
- **Key contributions:** Implemented the NO_SHOW transition and allocation release in one transaction. Preserved history and timestamps across retries, with tests for rollback, concurrent processing, and check-in races.

#### [SCRUM-77 — Add the scheduled no-show worker](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-77)

- **Branch:** `SCRUM-77-add-the-scheduled-no-show-worke`
- **Commit:** [Add the scheduled no-show worker](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/404b23daf6490aebfc85eb6e4d80445bce34a332)
- **Pull request:** [#22](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/22) — merged into `dev`.
- **Deliverables:** `reservation-service/app/worker.py`, `reservation-service/tests/test_worker.py`, `docker-compose.yml`.
- **Key contributions:** Added a separate worker that polls every 30 seconds and continues after individual processing failures. Added Compose configuration and tests for overdue release and recovery after restart.

#### [SCRUM-78 — Show no-show status and released availability](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-78)

- **Branch:** `SCRUM-78-show-no-show-status-and-release`
- **Commit:** [Verify no-show history and released availability](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/de93a19aafce33dd4df35a238e4a3a98d3e5b22e)
- **Pull request:** [#29](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/29) — merged into `dev`.
- **Deliverables:** `frontend/src/features/reservations/MyReservationsPage.test.tsx`, `reservation-service/tests/test_history_integration.py`, `reservation-service/integration/test_backend_integration.py`.
- **Key contributions:** Added tests showing no-show bookings remain visible in My Reservations and stored history. Verified that the released slot appears available in the catalog and can be booked again.

#### [SCRUM-79 — Test no-show timing and recovery](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-79)

- **Branch:** `SCRUM-79-test-no-show-timing-and-recover`
- **Commit:** [Test no-show deadline and retry behavior](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/bf585c95ae81726bc645f56f2ceda37204790842)
- **Pull request:** [#31](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/31) — merged into `dev`.
- **Deliverables:** `reservation-service/tests/test_service.py`.
- **Key contributions:** Added worker tests for the exact deadline, repeated processing, and equipment exclusion. Reused the existing release, restart, and check-in race tests to verify recovery without duplicate transitions.

### Kritagya Shrestha - Personal Reservations and Cancellation

> I added personal reservation history and cancellation APIs, built the My Reservations page, and tested ownership, cancellation rules, and rebooking released slots.

#### [SCRUM-60 — Add the personal reservations endpoint](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-60)

- **Branch:** `SCRUM-60-add-the-personal-reservations-e`
- **Commit:** [Add personal reservation history](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/585ec74d24541ad84fa31ddd91ce78d83ca27407)
- **Pull request:** [#15](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/15) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/service.py`, `reservation-service/app/modules/reservations/schemas.py`, `reservation-service/tests/test_api.py`, and `reservation-service/tests/test_personal_schemas.py`.
- **Key contributions:** Added an endpoint for students to view only their own reservations, including cancelled and no-show history. Included resource details, booking times, and status.

#### [SCRUM-61 — Implement reservation cancellation and allocation release](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-61)

- **Branch:** `SCRUM-61-implement-reservation-cancellat`
- **Commit:** [Implement cancellation and allocation release](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/94e2a256f63dc8d07b22c24da8c4caa692b5c2e4)
- **Pull request:** [#18](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/18) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/service.py`, `reservation-service/app/modules/reservations/router.py`, `reservation-service/tests/test_service.py`.
- **Key contributions:** Implemented owner-only cancellation for future confirmed bookings. Cancellation records timestamps and releases the allocation in one transaction while keeping the reservation history.

#### [SCRUM-62 — Build the My Reservations page](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-62)

- **Branch:** `SCRUM-62-build-the-my-reservations-page`
- **Commit:** [Build the My Reservations page](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/294b549531b01be43c1ef0e56f833115e0df0fc6)
- **Pull request:** [#20](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/20) — merged into `dev`.
- **Deliverables:** `frontend/src/features/reservations/MyReservationsPage.tsx`, `frontend/src/features/reservations/ReservationCard.tsx`, `frontend/src/features/reservations/eligibility.ts`.
- **Key contributions:** Built the My Reservations page with booking details, loading, empty, and error states. Added cancellation controls for eligible reservations.

#### [SCRUM-63 — Add cancellation confirmation and feedback](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-63)

- **Branch:** `SCRUM-63-add-cancellation-confirmation-a`
- **Commit:** [Add cancellation confirmation and feedback](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/037c17940c1727f701f1e022ab915d7e06717e73)
- **Pull request:** [#27](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/27) — merged into `dev`.
- **Deliverables:** `frontend/src/features/reservations/ReservationCard.tsx`, `frontend/src/features/reservations/MyReservationsPage.test.tsx`.
- **Key contributions:** Added cancellation confirmation, duplicate-submit protection, and success and error messages. Refreshed the list after cancellation and kept valid sessions signed in during service outages.

#### [SCRUM-64 — Test reservation privacy and cancellation](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-64)

- **Branch:** `SCRUM-64-test-reservation-privacy-and-ca`
- **Commit:** [Test reservation privacy and cancellation](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/732aa6a8391816e37e5eaaab6a939c3e9daf4861)
- **Pull request:** [#30](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/30) — merged into `dev`.
- **Deliverables:** `reservation-service/tests/test_service.py`, `reservation-service/integration/test_personal_reservations_integration.py`.
- **Key contributions:** Added tests for rejected cancellation requests, transaction rollback, and rebooking a cancelled slot. Verified that invalid attempts preserve records and successful cancellation releases the allocation.

### Puspa Raj Bhattarai - Room QR Check-In

> I added check-in storage, generated simulated room QR codes, implemented the check-in API and React page, and tested ownership, timing, repeat scans, and concurrency.

#### [SCRUM-65 — Add reservation check-in timestamp storage](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-65)

- **Branch:** `SCRUM-65-add-reservation-check-in-timest`
- **Commit:** [Add check-in storage and migration](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/ff28813bdb0f598ad30e618463404e81c222111c)
- **Pull request:** [#13](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/13) — merged into `dev`.
- **Deliverables:** `reservation-service/app/models/check_in.py`, `reservation-service/alembic/versions/0002_checkin_storage.py`, `reservation-service/tests/test_migrations.py`.
- **Key contributions:** Added check-in storage and a migration that preserves existing service bookings. Enforced one check-in record per reservation and retained the original successful timestamp.

#### [SCRUM-66 — Generate and validate simulated room QR codes](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-66)

- **Branch:** `SCRUM-66-generate-and-validate-simulated`
- **Commit:** [Generate and validate room QR codes](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/76b6066e88cd38460dc4d010095350424ef9751e)
- **Pull request:** [#24](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/24) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/qr.py`, `reservation-service/tests/test_qr.py`.
- **Key contributions:** Implemented simulated room QR payloads and SVG generation. Added validation for malformed codes, invalid room IDs, and scans for the wrong room.

#### [SCRUM-67 — Implement the authenticated room check-in endpoint](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-67)

- **Branch:** `SCRUM-67-implement-the-authenticated-roo`
- **Commit:** [Implement authenticated room check-in](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/8b55545e88851f87f5d967cd24a175a6985132f0)
- **Pull request:** [#25](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/25) — merged into `dev`.
- **Deliverables:** `reservation-service/app/modules/reservations/service.py`, `reservation-service/app/modules/reservations/router.py`, `specs/scrum-67-room-check-in-api.md`.
- **Key contributions:** Implemented owner-only room check-in within the 15-minute window, recording the timestamp and ACTIVE status together. Repeat scans return the original timestamp, and check-in coordinates with no-show processing to protect the allocation.

#### [SCRUM-68 — Build the room QR check-in interaction](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-68)

- **Branch:** `SCRUM-68-build-the-room-qr-check-in-inte`
- **Commit:** [Build the room check-in page](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/7cf4d3aaf1fae0e9c3e7a7873a84f3d4efe70909)
- **Pull request:** [#28](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/28) — merged into `dev`.
- **Deliverables:** `frontend/src/features/reservations/CheckInPage.tsx`, `frontend/src/features/reservations/CheckInPage.test.tsx`, `frontend/src/features/reservations/api.ts`.
- **Key contributions:** Built the React interaction for submitting a simulated QR scan and displaying its result and timestamp. Added duplicate-submit protection, focus handling, and updated reservation status.

#### [SCRUM-69 — Test room check-in rules and concurrency](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-69)

- **Branch:** `SCRUM-69-test-room-check-in-rules-and-co`
- **Commit:** [Add live check-in and consistency tests](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/80f17cad7296f4cf697a178f8f76f8ebe426c139)
- **Pull request:** [#32](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/32) — merged into `dev`.
- **Deliverables:** `reservation-service/integration/test_backend_integration.py`, `reservation-service/tests/test_service.py`, `specs/scrum-69-check-in-test-coverage.md`.
- **Key contributions:** Added live tests for first check-in, late repeat scans, ownership, and suspended accounts, plus three database consistency tests. Documented how these additions build on SCRUM-67's boundary and concurrency coverage.

### Abinash Ghimire - Waitlist Service

> I built the Waitlist service, added its database storage and APIs, connected the React join and leave controls, and tested queue ordering, duplicate requests, and service failures.

All five tasks below are **Done in Jira** and have merged pull requests into `dev`.

#### [SCRUM-80 — Create and configure the Waitlist service](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-80)

- **Branch:** `SCRUM-80-create-and-configure-the-waitlist`
- **Commit:** [Set up the Waitlist service](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/0f02df7e47dafe0477a3b8b445811075c154fa81)
- **Pull request:** [#14](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/14) — merged into `dev`.
- **Deliverables:** `waitlist/app/config.py`, `waitlist/app/auth.py`, `waitlist/app/health.py`, and `waitlist/Dockerfile`.
- **Key contributions:** Created a FastAPI service with environment settings, Docker setup, and health checks. Connected it to the backend to verify the signed-in student's account and return a retryable error when the backend is unavailable.

#### [SCRUM-81 — Add waitlist storage and queue constraints](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-81)

- **Branch:** `SCRUM-81-add-waitlist-storage-and-queue-`
- **Commit:** [Add waitlist storage and queue rules](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/4d0890b3458cf672e91b0eb5596197416d167350)
- **Pull request:** [#17](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/17) — merged into `dev`.
- **Deliverables:** `waitlist/app/models/waitlist_entry.py`, `waitlist/app/repository.py`, and `waitlist/alembic/versions/0001_waitlist_storage.py`.
- **Key contributions:** Added the waitlist model and migration, with database protection against duplicate active entries. Defined queues by resource and exact time interval, ordered by join time and entry ID.

#### [SCRUM-82 — Implement waitlist join, list, and leave endpoints](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-82)

- **Branch:** `SCRUM-82-waitlist-join-list-and-leave-endpoints`
- **Commit:** [Implement waitlist APIs](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/d1935f851da9fbe56081f295164f96c1556d1816)
- **Pull request:** [#26](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/26) — merged into `dev`.
- **Deliverables:** `waitlist/app/router.py`, `waitlist/app/service.py`, `waitlist/app/service_clients.py`, and `waitlist/tests/test_endpoints.py`.
- **Key contributions:** Implemented authenticated join, list, and leave endpoints with resource, availability, and booking-limit checks. Students can see and cancel only their own entries; leaving preserves history and updates queue positions.

#### [SCRUM-83 — Build waitlist controls and position displays](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-83)

- **Branch:** `SCRUM-83-build-waitlist-controls-and-pos`
- **Commit:** [Build React waitlist controls](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/48782a2d15b9decf5734ac8322d980c37b4bd932)
- **Pull request:** [#35](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/35) — merged into `dev`.
- **Deliverables:** `frontend/src/features/waitlists/MyWaitlistsPage.tsx`, `JoinWaitlistForm.tsx`, `waitlists.test.tsx`, and `frontend/proxy.ts`.
- **Key contributions:** Built the My Waitlists page with join and leave controls, queue positions, and links from resource and booking pages. Added duplicate-submit protection, refreshed positions after changes, and kept students signed in during temporary service outages.

#### [SCRUM-84 — Test waitlist validation and queue behavior](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-84)

- **Branch:** `SCRUM-84-test-waitlist-validation`
- **Commit:** [Add waitlist regression tests and booking retry fix](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/b69f38e4fafb0291a214cd0fea5d6fb686fe44a6)
- **Pull request:** [#36](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/36) — merged into `dev`.
- **Deliverables:** `waitlist/tests/test_waitlist_http_concurrency.py`, `test_waitlist_api_contract.py`, `test_waitlist_policy_boundaries.py`, and `specs/scrum-84-waitlist-verification.md`.
- **Key contributions:** Tested concurrent duplicate joins, queue ordering, ownership, cancellation history, booking limits, and dependency failures. Integration testing also exposed a booking deadlock, which I fixed with one bounded retry and regression tests.

#### Testing and Integration

The [October 30 verification results](specs/scrum-84-waitlist-verification.md) record **211 Waitlist, 519 backend, 239 Reservation-service, and 189 frontend tests passed**, plus 15 isolated Compose integration checks. The Python and Compose suites reported no skips. These are recorded sprint results; this README update did not rerun them. Joining a waitlist does not reserve or hold a resource; automatic offers are still future work.

The 25 task commits and merged PR records are dated before the October 30 sprint cutoff. This README update was prepared after the sprint. The parent stories SCRUM-8, SCRUM-9, SCRUM-26, SCRUM-44, and SCRUM-53 were still To Do when checked and need review before closure.

## Sprint 2 Burn-Up Chart

![Sprint 2 burn-up chart, October 14–30, 2026](images/sprint2%20burnup.png)

**Sprint dates:** October 14–30, 2026.

The sprint scope stayed at **50 story points**, and completed work reached **50 points by the planned sprint end**. Progress increased throughout the sprint, with a larger rise on the final day. The red scope line stayed flat, showing that the total estimated scope remained unchanged.

## Next Steps for Sprint 3

Historical Sprint 2 planning proposals follow. Actual Sprint 3 assignments and completed deliverables are recorded in [Sprint 3 Contributions](#sprint-3-contributions).

### Niraj Bhattarai

- Improve Reservation-service reliability and add repeatable load tests for booking and availability.
- Test local backend replicas under high and low demand, measuring response times and resource use.
- Keep service startup instructions and CI checks current as the remaining features are integrated.

### Bidhan Paudel

- Add suggestions for available alternatives that match the requested category, capacity, and features.
- Test matching against existing availability filters so suggested resources meet the student's requirements.
- Extend no-show recovery tests as the team connects released slots to waitlist offers.

### Kritagya Shrestha

- Agree on reservation caps and fairness rules with the team, then apply them to bookings and offer claims.
- Test that cancellation, retries, and competing claims preserve correct reservation history and allocations.
- Improve the My Reservations page as offers and other reservation states are added.

### Puspa Raj Bhattarai

- Extend administrator resource-management controls for maintenance, retirement, and other inventory changes.
- Add permission tests so students cannot perform administrator actions.
- Add browser coverage for room check-in and verify how inventory changes affect existing reservations.

### Abinash Ghimire

- Work with the team to define and implement offers when a waitlisted resource becomes available, including expiry and accept/decline behavior.
- Add tests for competing offer claims, direct bookings, and retries once the offer rules are agreed.
- Add a browser test for the join/list/leave flow and update README contribution entries as each task is completed.

## Sprint 2 Waitlist Demo

Use the integrated `dev` code and the [Reservation-service startup instructions](reservation-service/README.md#frontend-routing-and-coordinated-cutover). Booking and waitlist validation must use the same Reservation storage.

1. Book a future slot, then use another student account to join the waitlist for that exact resource and interval.
2. Join with a third student and show the two students' queue positions and separate personal lists.
3. Have the first waiting student leave, refresh the second student's list, and show the updated position.
4. Explain that joining records interest; it does not create a reservation or automatically offer the released slot.

## Sprint 3 Contributions

**Sprint dates:** November 9–20, 2026 (America/Chicago). Sprint 3 is the final sprint. The team designates [`dev`](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/dev/) as its final demo branch.

All **23 tasks** below are **Done in Jira** and have task branches and commits integrated into `dev`. **22 have merged Bitbucket pull requests**; SCRUM-110 is the team-testing exception explained below. Links point to the integrated task commits, including commits that combine the task's development history into one commit. Jira titles, assignees, commits, and PR states were checked through MCP on November 25, 2026. SCRUM-110's evidence commit is dated November 21, after the planned sprint end.

### Niraj Bhattarai - Booking Controls and Notifications

> I connected live booking rules and personal booking permissions, added persistent notifications and their interface, and verified booking and offer journeys through the gateway.

#### [SCRUM-93 — Apply live booking rules and consistent feature errors](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-93)

- **Branch:** `SCRUM-93-apply-live-booking-rules-and-co`
- **Commit:** [1f7ac64 — Apply live booking rules and consistent feature errors](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/1f7ac647c7012ad9653204b381c31dfd3081f61c)
- **Pull request:** [#40](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/40) — merged into `dev`.
- **Deliverables:** [frontend/src/api.ts](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/1f7ac647c7012ad9653204b381c31dfd3081f61c/frontend/src/api.ts), [frontend/src/features/reservations/ReservationPage.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/1f7ac647c7012ad9653204b381c31dfd3081f61c/frontend/src/features/reservations/ReservationPage.tsx), [frontend/src/features/reservations/validation.ts](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/1f7ac647c7012ad9653204b381c31dfd3081f61c/frontend/src/features/reservations/validation.ts).
- **Key contributions:** Loaded booking rules from the running service instead of relying only on frontend defaults. Preserved structured feature errors so booking and waitlist screens can display field errors and retryable outages consistently.

#### [SCRUM-94 — Allow administrators to manage their own bookings](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-94)

- **Branch:** `SCRUM-94-allow-administrators-to-manage-`
- **Commit:** [3b772d6 — Allow administrators to manage their own bookings](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/3b772d6dd72d3bf5c4cc66d14e78127bee367897)
- **Pull request:** [#46](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/46) — merged into `dev`.
- **Deliverables:** [reservation-service/app/modules/reservations/dependencies.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/3b772d6dd72d3bf5c4cc66d14e78127bee367897/reservation-service/app/modules/reservations/dependencies.py), [frontend/src/features/reservations/MyReservationsPage.test.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/3b772d6dd72d3bf5c4cc66d14e78127bee367897/frontend/src/features/reservations/MyReservationsPage.test.tsx), [reservation-service/integration/test_personal_reservations_integration.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/3b772d6dd72d3bf5c4cc66d14e78127bee367897/reservation-service/integration/test_personal_reservations_integration.py).
- **Key contributions:** Enabled administrators to view and cancel their own bookings using the personal reservation flow. Preserved ownership checks and tested both student and administrator behavior with isolated live fixtures.

#### [SCRUM-95 — Store simple in-app notifications and room reminders](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-95)

- **Branch:** `SCRUM-95-store-simple-in-app-notificatio`
- **Commit:** [7306524 — Store simple in-app notifications and room reminders](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/7306524c4e7a0c17d9a558bb799facf1cbe55008)
- **Pull request:** [#52](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/52) — merged into `dev`.
- **Deliverables:** [reservation-service/app/models/notification.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/7306524c4e7a0c17d9a558bb799facf1cbe55008/reservation-service/app/models/notification.py), [reservation-service/app/modules/notifications/processing.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/7306524c4e7a0c17d9a558bb799facf1cbe55008/reservation-service/app/modules/notifications/processing.py), [reservation-service/app/modules/notifications/reminders.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/7306524c4e7a0c17d9a558bb799facf1cbe55008/reservation-service/app/modules/notifications/reminders.py).
- **Key contributions:** Added persistent owner-only notifications, unread/read updates, booking confirmations, offer notices, and room reminders. Scheduled retry-safe processing in the existing worker and suppressed stale notices and duplicate deliveries.

#### [SCRUM-96 — Show notifications using the existing interface](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-96)

- **Branch:** `SCRUM-96-show-notifications-using-the-ex`
- **Commit:** [0da8ea6 — Show notifications using the existing interface](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/0da8ea639271520c261bb0c13b5c548a8592dfb6)
- **Pull request:** [#55](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/55) — merged into `dev`.
- **Deliverables:** [frontend/src/features/notifications/NotificationsPage.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0da8ea639271520c261bb0c13b5c548a8592dfb6/frontend/src/features/notifications/NotificationsPage.tsx), [frontend/src/features/offers/OfferDetailsPage.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0da8ea639271520c261bb0c13b5c548a8592dfb6/frontend/src/features/offers/OfferDetailsPage.tsx), [reservation-service/app/modules/reservations/offer_details.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0da8ea639271520c261bb0c13b5c548a8592dfb6/reservation-service/app/modules/reservations/offer_details.py).
- **Key contributions:** Connected notification lists, popups, unread indicators, mark-read controls, and optional browser alerts to the APIs. Added links to current owned bookings and offers, owner-only offer details, and recovery from refresh failures.

#### [SCRUM-97 — Verify personal booking fixes and notification journeys](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-97)

- **Branch:** `SCRUM-97-verify-personal-booking-fixes-a`
- **Commit:** [152deb6 — Verify personal booking fixes and notification journeys](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/152deb600c53390d89c7c13794899a865a66bff3)
- **Pull request:** [#59](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/59) — merged into `dev`.
- **Deliverables:** [reservation-service/integration/test_personal_booking_gateway.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/152deb600c53390d89c7c13794899a865a66bff3/reservation-service/integration/test_personal_booking_gateway.py), [reservation-service/integration/test_offer_journeys_gateway.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/152deb600c53390d89c7c13794899a865a66bff3/reservation-service/integration/test_offer_journeys_gateway.py), [reservation-service/integration/verify_gateway_outage.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/152deb600c53390d89c7c13794899a865a66bff3/reservation-service/integration/verify_gateway_outage.py).
- **Key contributions:** Added checks through the real gateway for personal booking permissions, notifications, duplicate-safe retries, session expiry, and dependency outages. Exercised offer acceptance, decline, and natural expiry with the real worker and added frontend regressions.

### Bidhan Paudel - Data Cutover and Deployment Packaging

> I inventoried legacy bookings, implemented a safe import tool, packaged the application behind a gateway, and coordinated migrations, retained-data checks, and release procedures.

#### [SCRUM-102 — Inspect existing records and define the safe cutover](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-102)

- **Branch:** `SCRUM-102-inspect-existing-records-and-d`
- **Commit:** [0be0ac6 — Inspect existing records and define the safe cutover](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/0be0ac65e0be632f8406e1d2d8bf84bcc60ff336)
- **Pull request:** [#39](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/39) — merged into `dev`.
- **Deliverables:** [docs/scrum-102-local-inventory.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0be0ac65e0be632f8406e1d2d8bf84bcc60ff336/docs/scrum-102-local-inventory.md), [docs/scrum-102-cutover-plan.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0be0ac65e0be632f8406e1d2d8bf84bcc60ff336/docs/scrum-102-cutover-plan.md).
- **Key contributions:** Inventoried legacy booking records and defined a paused-write cutover with paired database backups, compatibility checks, import ordering, verification, and rollback. Documented conflicts requiring a decision before any import.

#### [SCRUM-103 — Migrate legacy bookings and verify retained records](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-103)

- **Branch:** `SCRUM-103-migrate-legacy-bookings-and-ve`
- **Commit:** [c296bdc — Migrate legacy bookings and verify retained records](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/c296bdc38d3a7d2448d529070dfe38f2ae6d2832)
- **Pull request:** [#42](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/42) — merged into `dev`.
- **Deliverables:** [reservation-service/app/legacy_booking_command.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/c296bdc38d3a7d2448d529070dfe38f2ae6d2832/reservation-service/app/legacy_booking_command.py), [reservation-service/app/legacy_booking_copy.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/c296bdc38d3a7d2448d529070dfe38f2ae6d2832/reservation-service/app/legacy_booking_copy.py), [docs/scrum-103-import-runbook.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/c296bdc38d3a7d2448d529070dfe38f2ae6d2832/docs/scrum-103-import-runbook.md).
- **Key contributions:** Implemented a guarded legacy-booking import that preserves identifiers, timestamps, history, and allocation links. Added atomic copying, conflict detection, sequence advancement, repeat-run verification, and tests; providing the tool does not establish that hosted legacy data was imported.

#### [SCRUM-104 — Package the existing stack for public serving](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-104)

- **Branch:** `SCRUM-104-package-the-existing-stack-for`
- **Commit:** [55a10c7 — Package the existing stack for public serving](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/55a10c7e83ae498af724e1ea7000cd4da4f7affb)
- **Pull request:** [#49](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/49) — merged into `dev`.
- **Deliverables:** [compose.production.yml](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/55a10c7e83ae498af724e1ea7000cd4da4f7affb/compose.production.yml), [frontend/nginx.conf](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/55a10c7e83ae498af724e1ea7000cd4da4f7affb/frontend/nginx.conf), [docs/SCRUM-104-deployment-guide.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/55a10c7e83ae498af724e1ea7000cd4da4f7affb/docs/SCRUM-104-deployment-guide.md).
- **Key contributions:** Packaged the frontend build behind a gateway with application-route fallback and same-origin API routing. Kept APIs, worker, and both databases private, added migration jobs and restart policies, and prepared optional HTTPS ingress.

#### [SCRUM-105 — Coordinate migrations, routing, and release checks](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-105)

- **Branch:** `SCRUM-105-coordinate-migrations-routing-`
- **Commit:** [cc2c1be — Coordinate migrations, routing, and release checks](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/cc2c1bea47e3650fee8912f446bd9202b2d8eba3)
- **Pull request:** [#50](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/50) — merged into `dev`.
- **Deliverables:** [ci/check_shared_migration_heads.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/cc2c1bea47e3650fee8912f446bd9202b2d8eba3/ci/check_shared_migration_heads.py), [backend/tests/test_shared_migration_retention.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/cc2c1bea47e3650fee8912f446bd9202b2d8eba3/backend/tests/test_shared_migration_retention.py), [docs/SCRUM-104-deployment-guide.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/cc2c1bea47e3650fee8912f446bd9202b2d8eba3/docs/SCRUM-104-deployment-guide.md).
- **Key contributions:** Coordinated Backend and Waitlist migration histories on their shared database and Reservation migrations on its separate database. Added retained-data and gateway checks, adapted CI, and documented backup, update, and rollback procedures.

### Kritagya Shrestha - Protected Offers and Reallocation

> I implemented queue selection, protected offers, claims, expiry and decline handling, and the frontend controls for responding to offers.

#### [SCRUM-86 — Add authenticated queue selection and acknowledgment operations](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-86)

- **Branch:** `SCRUM-86-add-authenticated-queue-selecti`
- **Commit:** [0423656 — Add authenticated queue selection and acknowledgment operations](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/0423656a6bb62e47b8a22edf8dbd493bc5ac3626)
- **Pull request:** [#41](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/41) — merged into `dev`.
- **Deliverables:** [waitlist/app/internal_service.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0423656a6bb62e47b8a22edf8dbd493bc5ac3626/waitlist/app/internal_service.py), [waitlist/app/internal_router.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0423656a6bb62e47b8a22edf8dbd493bc5ac3626/waitlist/app/internal_router.py), [specs/scrum-86-waitlist-internal-operations.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0423656a6bb62e47b8a22edf8dbd493bc5ac3626/specs/scrum-86-waitlist-internal-operations.md).
- **Key contributions:** Added service-authenticated selection and acknowledgment for an exact resource/time queue. Preserved join-time ordering, stable operation IDs, and safe retries when a student leaves during selection.

#### [SCRUM-87 — Create protected offers and recover interrupted queue processing](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-87)

- **Branch:** `SCRUM-87-create-protected-offers-and-rec`
- **Commit:** [5a791ed — Create protected offers and recover interrupted queue processing](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/5a791ed1e99e176d604f80e672dd1f3cf5f6ac35)
- **Pull request:** [#47](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/47) — merged into `dev`.
- **Deliverables:** [reservation-service/app/modules/reservations/queue_processing.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/5a791ed1e99e176d604f80e672dd1f3cf5f6ac35/reservation-service/app/modules/reservations/queue_processing.py), [reservation-service/app/models/offer.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/5a791ed1e99e176d604f80e672dd1f3cf5f6ac35/reservation-service/app/models/offer.py), [specs/scrum-87-protected-offers.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/5a791ed1e99e176d604f80e672dd1f3cf5f6ac35/specs/scrum-87-protected-offers.md).
- **Key contributions:** Recorded durable queue-processing work when cancellation or no-show releases capacity. Protected the slot during selection, checked recipient eligibility, and recovered interrupted processing without creating duplicate offers.

#### [SCRUM-88 — Implement atomic offer claims and remaining-time reservations](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-88)

- **Branch:** `SCRUM-88-implement-atomic-offer-claims-a`
- **Commit:** [75f7dd6 — Implement atomic offer claims and remaining-time reservations](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/75f7dd6c17d2f57fc4838db5aa7f8f5ba713c8dd)
- **Pull request:** [#48](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/48) — merged into `dev`.
- **Deliverables:** [reservation-service/app/modules/reservations/offer_claims.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/75f7dd6c17d2f57fc4838db5aa7f8f5ba713c8dd/reservation-service/app/modules/reservations/offer_claims.py), [reservation-service/app/modules/reservations/offer_leave.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/75f7dd6c17d2f57fc4838db5aa7f8f5ba713c8dd/reservation-service/app/modules/reservations/offer_leave.py), [specs/scrum-88-claim-leave-coordination.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/75f7dd6c17d2f57fc4838db5aa7f8f5ba713c8dd/specs/scrum-88-claim-leave-coordination.md).
- **Key contributions:** Implemented owner-only claims for unexpired offers, converting protected capacity into a reservation in one transaction. Coordinated claims with waitlist leaving and retried cross-service delivery without duplicating accepted bookings.

#### [SCRUM-89 — Expire and decline offers without releasing accepted bookings](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-89)

- **Branch:** `SCRUM-89-expire-and-decline-offers-witho`
- **Commit:** [243667c — Expire and decline offers without releasing accepted bookings](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/243667cb59524b0191dfeaebb7e620cbca67666a)
- **Pull request:** [#54](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/54) — merged into `dev`.
- **Deliverables:** [reservation-service/app/modules/reservations/offer_closure.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/243667cb59524b0191dfeaebb7e620cbca67666a/reservation-service/app/modules/reservations/offer_closure.py), [reservation-service/app/modules/reservations/offer_cleanup.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/243667cb59524b0191dfeaebb7e620cbca67666a/reservation-service/app/modules/reservations/offer_cleanup.py), [specs/scrum-89-offer-closure.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/243667cb59524b0191dfeaebb7e620cbca67666a/specs/scrum-89-offer-closure.md).
- **Key contributions:** Added decline, expiry cleanup, queue continuation, and retryable terminal-state delivery. Repeated or delayed cleanup preserves an accepted booking and its allocation; retained-offer checks identify unsafe rollout states.

#### [SCRUM-90 — Add offer actions and verify reallocation end to end](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-90)

- **Branch:** `SCRUM-90-add-offer-actions-and-verify-re`
- **Commit:** [301d942 — Add offer actions and verify reallocation end to end](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/301d9420d37867f95e327d8c98df59e7163783c9)
- **Pull request:** [#56](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/56) — merged into `dev`.
- **Deliverables:** [frontend/src/features/waitlists/MyWaitlistsPage.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/301d9420d37867f95e327d8c98df59e7163783c9/frontend/src/features/waitlists/MyWaitlistsPage.tsx), [frontend/src/features/waitlists/WaitlistOfferSession.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/301d9420d37867f95e327d8c98df59e7163783c9/frontend/src/features/waitlists/WaitlistOfferSession.tsx), [reservation-service/tests/test_offer_reads.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/301d9420d37867f95e327d8c98df59e7163783c9/reservation-service/tests/test_offer_reads.py).
- **Key contributions:** Exposed the student's pending offers and added accept/decline controls in My Waitlists. Added expiry and stale-response handling, refreshed resolved entries, and tested offer reads and frontend actions.

### Puspa Raj Bhattarai - Camera Check-In and Public Demo

> I researched hosting, added guided room check-in and camera scanning, prepared and documented the HTTPS demo, and recorded the real-phone verification performed with the team.

#### [SCRUM-106 — Validate a genuinely free public hosting route](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-106)

- **Branch:** `SCRUM-106-validate-a-genuinely-free-publ`
- **Commit:** [811debf — Validate a genuinely free public hosting route](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/811debfbd2bffe151fd53c4e64415fdb7e41e462)
- **Pull request:** [#43](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/43) — merged into `dev`.
- **Deliverables:** [specs/scrum-106-hosting-requirements.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/811debfbd2bffe151fd53c4e64415fdb7e41e462/specs/scrum-106-hosting-requirements.md), [specs/scrum-106-hosting-comparison.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/811debfbd2bffe151fd53c4e64415fdb7e41e462/specs/scrum-106-hosting-comparison.md), [specs/scrum-106-hosting-decision.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/811debfbd2bffe151fd53c4e64415fdb7e41e462/specs/scrum-106-hosting-decision.md).
- **Key contributions:** Compared hosting options against the full stack's worker, database, persistence, HTTPS, and browser requirements. Recorded account, capacity, billing, and real-device checks rather than treating advertised free allowances as a verified deployment. The initial decision selected no host; SCRUM-109 records the later demo arrangement.

#### [SCRUM-107 — Start room check-in from My Reservations](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-107)

- **Branch:** `SCRUM-107-start-room-check-in-from-my-re`
- **Commit:** [f41fd91 — Start room check-in from My Reservations](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/f41fd91ea8d2daf740fc1b01d37603130317661f)
- **Pull request:** [#45](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/45) — merged into `dev`.
- **Deliverables:** [frontend/src/features/reservations/ReservationCard.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/f41fd91ea8d2daf740fc1b01d37603130317661f/frontend/src/features/reservations/ReservationCard.tsx), [frontend/src/features/resources/DownloadRoomQr.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/f41fd91ea8d2daf740fc1b01d37603130317661f/frontend/src/features/resources/DownloadRoomQr.tsx), [reservation-service/tests/test_room_qr_api.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/f41fd91ea8d2daf740fc1b01d37603130317661f/reservation-service/tests/test_room_qr_api.py).
- **Key contributions:** Added guided room check-in from My Reservations with the owned booking, room, time, and stored deadline. Added administrator download of printable room QR codes and tests for eligibility, stored deadlines, and authenticated SVG responses.

#### [SCRUM-108 — Scan room QR codes with the device camera](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-108)

- **Branch:** `SCRUM-108-scan-room-qr-codes-with-the-de`
- **Commit:** [892bc9b — Scan room QR codes with the device camera](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/892bc9b6d592268d631078370ee978455c3af16f)
- **Pull request:** [#51](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/51) — merged into `dev`.
- **Deliverables:** [frontend/src/features/reservations/CameraScanner.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/892bc9b6d592268d631078370ee978455c3af16f/frontend/src/features/reservations/CameraScanner.tsx), [frontend/src/features/reservations/CheckInPage.scanner.test.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/892bc9b6d592268d631078370ee978455c3af16f/frontend/src/features/reservations/CheckInPage.scanner.test.tsx), [frontend/src/features/reservations/CheckInPage.tsx](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/892bc9b6d592268d631078370ee978455c3af16f/frontend/src/features/reservations/CheckInPage.tsx).
- **Key contributions:** Integrated local QR decoding from the device camera with an explicit camera-start action. Scanning fills the field and waits for confirmation; wrong-room codes, permission denial, manual fallback, duplicate submissions, and camera-track cleanup have focused test coverage.

#### [SCRUM-109 — Publish the prepared application over HTTPS](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-109)

- **Branch:** `SCRUM-109-publish-the-prepared-applicati`
- **Commit:** [780d43d — Publish the prepared application over HTTPS](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/780d43d66409c633e928be1768c539c11e582467)
- **Pull request:** [#58](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/58) — merged into `dev`.
- **Deliverables:** [docs/SCRUM-109-demo-deployment.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/780d43d66409c633e928be1768c539c11e582467/docs/SCRUM-109-demo-deployment.md), [docs/ai-dev-reports/SCRUM-109-curiosity-report-2026-11-20.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/780d43d66409c633e928be1768c539c11e582467/docs/ai-dev-reports/SCRUM-109-curiosity-report-2026-11-20.md).
- **Key contributions:** Versioned the demo deployment configuration and recorded public HTTPS, API routing, reboot persistence, backup/restore, and local upgrade/rollback evidence. Documented the accepted temporary tunnel, URL recovery, and phone login. The VM uses trial funding; a permanent free hosting route was not established.

#### [SCRUM-110 — Verify camera check-in on the deployed application](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-110)

- **Branch:** `SCRUM-110-verify-camera-check-in-on-the-`
- **Commit:** [45c5780 — Verify camera check-in on the deployed application](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/45c578007da0835743ba315c5e55dcc7c496e1b9)
- **Pull request exception:** No PR. This was a personal phone test performed together by the team during a meeting, rather than an application-code change. The team decided a separate PR was unnecessary and integrated the verification record into `dev`. It remains attributed to Puspa, the Jira assignee and evidence author; team participation is not counted as additional individual implementation tasks.
- **Deliverables:** [specs/scrum-110-verification.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/45c578007da0835743ba315c5e55dcc7c496e1b9/specs/scrum-110-verification.md), [docs/ai-dev-reports/SCRUM-110-curiosity-report-2026-11-21.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/45c578007da0835743ba315c5e55dcc7c496e1b9/docs/ai-dev-reports/SCRUM-110-curiosity-report-2026-11-21.md).
- **Key contributions:** Recorded the team meeting's real-phone testing: guided entry, camera scan and explicit confirmation, wrong-room feedback, manual fallback, camera cleanup, repeat success, and refreshed status. Corroborated reported phone behavior with public API, database, and worker-driven availability checks; documented unverified deadline and concurrent-tap cases.

### Abinash Ghimire - Service Authentication and Reservation Safety

> I secured background service APIs, enforced the shared reservation cap, connected scheduled completion and Waitlist coordination, and verified concurrency and failure recovery.

#### [SCRUM-98 — Authenticate the minimal background service APIs](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-98)

- **Branch:** `SCRUM-98-Authenticate-the-minimal-background-service`
- **Commit:** [0066c98 — Authenticate the minimal background service APIs](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/0066c9863a9219fcb4ad09ac2fb61044b8d88a72)
- **Pull request:** [#38](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/38) — merged into `dev`.
- **Deliverables:** [backend/app/modules/internal/router.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0066c9863a9219fcb4ad09ac2fb61044b8d88a72/backend/app/modules/internal/router.py), [waitlist/app/internal_auth.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0066c9863a9219fcb4ad09ac2fb61044b8d88a72/waitlist/app/internal_auth.py), [specs/scrum-98-internal-service-contract.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/0066c9863a9219fcb4ad09ac2fb61044b8d88a72/specs/scrum-98-internal-service-contract.md).
- **Key contributions:** Added restricted account/resource reads and authenticated background communication between services. Separated service credentials from human login tokens, validated configuration, and tested unauthorized callers and live HTTP integration.

#### [SCRUM-99 — Enforce the shared two-reservation account limit](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-99)

- **Branch:** `SCRUM-99-Enforce-the-shared-two-reservation-account-limit`
- **Commit:** [26c8bef — Enforce the shared two-reservation account limit](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/26c8bef8d18bc3608912c5b3cf860715424d2a73)
- **Pull request:** [#44](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/44) — merged into `dev`.
- **Deliverables:** [reservation-service/app/modules/reservations/account_limit.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/26c8bef8d18bc3608912c5b3cf860715424d2a73/reservation-service/app/modules/reservations/account_limit.py), [reservation-service/tests/test_account_limit.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/26c8bef8d18bc3608912c5b3cf860715424d2a73/reservation-service/tests/test_account_limit.py), [specs/scrum-99-account-reservation-limit.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/26c8bef8d18bc3608912c5b3cf860715424d2a73/specs/scrum-99-account-reservation-limit.md).
- **Key contributions:** Enforced the shared limit of two ongoing or upcoming reservations for direct bookings and offer claims. Serialized competing operations for one account and exposed the limit through booking rules, with live concurrency tests.

#### [SCRUM-100 — Complete scheduled reservations safely](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-100)

- **Branch:** `SCRUM-100-complete-scheduled-reservation`
- **Commit:** [b40660b — Complete scheduled reservations safely](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/b40660b2e4128f43bdba8c847895d211ea773243)
- **Pull request:** [#53](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/53) — merged into `dev`.
- **Deliverables:** [reservation-service/app/modules/reservations/completion.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/b40660b2e4128f43bdba8c847895d211ea773243/reservation-service/app/modules/reservations/completion.py), [waitlist/app/claim_service.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/b40660b2e4128f43bdba8c847895d211ea773243/waitlist/app/claim_service.py), [specs/scrum-100-scheduled-completion-and-waitlist-claims.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/b40660b2e4128f43bdba8c847895d211ea773243/specs/scrum-100-scheduled-completion-and-waitlist-claims.md).
- **Key contributions:** Added safe scheduled completion and connected Waitlist claim, leave, and offer-closure receivers. Preserved accepted reservations during retries and service interruptions, with cross-service recovery tests and worker integration.

#### [SCRUM-101 — Verify reservation rules and service failure handling](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-101)

- **Branch:** `SCRUM-101-Verify-reservation-rules-and-service-failure-handling`
- **Commit:** [5f2e270 — Verify reservation rules and service failure handling](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/5f2e2705bf3d2dc8aa7b513bcfcfaf4749190b14)
- **Pull request:** [#57](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/57) — merged into `dev`.
- **Deliverables:** [reservation-service/tests/test_reservation_rules_live.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/5f2e2705bf3d2dc8aa7b513bcfcfaf4749190b14/reservation-service/tests/test_reservation_rules_live.py), [reservation-service/ci/verify.py](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/5f2e2705bf3d2dc8aa7b513bcfcfaf4749190b14/reservation-service/ci/verify.py), [specs/scrum-101-verification.md](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/5f2e2705bf3d2dc8aa7b513bcfcfaf4749190b14/specs/scrum-101-verification.md).
- **Key contributions:** Verified reservation caps, authenticated service calls, concurrent requests, and recovery from dependency failures using real service processes and PostgreSQL. Updated the CI verifier timeout and recorded a full post-rebase run with zero skips.

### Testing and Integration

The [SCRUM-101 post-rebase verification](specs/scrum-101-verification.md#post-rebase-verification--november-20-2026) records **725 Reservation, 581 Backend, and 524 Waitlist tests**, plus **9 authenticated HTTP smoke checks**: **1,839 passing checks with zero skips**. These are recorded task-branch results, not a new run against the final demo commit. [SCRUM-97's report](docs/ai-dev-reports/SCRUM-97-curiosity-report-2026-11-20.md) separately records real gateway booking, notification, outage, and offer journeys; its focused runs are not added to that total.

The [SCRUM-109 PR review record](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/780d43d66409c633e928be1768c539c11e582467/docs/SCRUM-109-demo-deployment.md#pr-58-review-follow-up) records **746 Reservation tests passed**, frontend lint/typecheck/build passed, and **471 frontend tests passed with one SVG Blob assertion failure**, also reproduced on the review's merge base. It records no successful hosted Bitbucket Pipeline run for that PR. These results do not establish that every check passes on final `dev`.

The [SCRUM-110 deployed verification](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/45c578007da0835743ba315c5e55dcc7c496e1b9/specs/scrum-110-verification.md) records an iPhone 14 Pro Max test over Wi-Fi, with user-reported camera behavior corroborated by API responses, one stored check-in row on repeated success, and both catalog endpoints becoming available after worker-driven no-show release. Exact deadline rejection and overlapping rapid taps were not verified on the phone.

## Sprint 3 Final Demo

**[Open the Live Demo](https://suggestions-investigate-opinion-sufficient.trycloudflare.com/login)** in a browser; no local setup is required. Register or sign in to explore the hosted application. The login page was reachable on November 25, 2026; the integrated feature demonstration below uses `dev`.

Use the final [`dev` source](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/dev/) for the integrated demonstration. The [deployment record](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/780d43d66409c633e928be1768c539c11e582467/docs/SCRUM-109-demo-deployment.md) and [phone verification](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/45c578007da0835743ba315c5e55dcc7c496e1b9/specs/scrum-110-verification.md) describe a public application deployed from **`892bc9b`**, an earlier revision than final `dev`. The phone results therefore do not verify later notifications and offer changes on the public deployment. The exact frontend build provenance was not established.

The last recorded HTTPS access used a temporary Cloudflare Quick Tunnel. Its URL can change on restart; obtain the current URL using the deployment record's recovery procedure before presenting. The recorded demo uses a trial-funded VM and does not establish permanent free hosting or current uptime.

1. Sign in, browse rooms/equipment, and reserve an available future slot. Show the booking in My Reservations and demonstrate overlap rejection with another account.
2. On an eligible room booking, open **Check in** from My Reservations. Scan the matching administrator-downloaded room QR, show that scanning only fills the field, then press **Check in** and refresh the reservation status.
3. On integrated `dev`, have another student join the exact booked resource/time queue. Cancel the original booking and show the worker-created offer, notification, and accept/decline action. Show that accepting creates one reservation and that retrying does not duplicate it.
4. Demonstrate the shared two-reservation cap and owner-only history. Use the linked automated and recorded live evidence for timing, concurrency, and failure-recovery cases that cannot be shown within presentation time.

## Final Sprint Closeout

**Sprint 3 is the last sprint; no Sprint 4 or next-sprint work is planned.** The earlier “Next Steps for Sprint 2” and “Next Steps for Sprint 3” sections are historical planning records, not new commitments.

Remaining release limitations are recorded rather than presented as completed work: the known frontend SVG test failure, final combined checks and hosted Pipeline evidence, the older public deployment revision, temporary hosting, and the narrower phone cases listed above. The legacy-import implementation does not imply that old demo bookings were imported into the hosted databases.

Jira still lists parent stories **SCRUM-85, SCRUM-91, SCRUM-92, SCRUM-111, and SCRUM-112** as **To Do** despite their completed child tasks. The README reports the child tasks individually and does not treat those parent stories as closed. The final team retrospective is a separate submission using the instructor's template, with each member's own reflection and measurable improvement statement.

## Testing and CI

Run these checks from the repository root with the local environment configured:

```powershell
docker compose run --rm frontend npm run lint
docker compose run --rm frontend npm run typecheck
docker compose run --rm frontend npm test
docker compose run --rm frontend npm run build
docker compose run --rm backend ruff check app tests
docker compose run --rm backend pytest
docker compose run --rm backend alembic upgrade head
docker compose run --rm waitlist pytest
```

To include real PostgreSQL integration, migration, and concurrency tests against the local Compose database:

```powershell
docker compose run --rm backend sh -c 'MIGRATION_TEST_DATABASE_URL="$DATABASE_URL" pytest'
```

These tests create and clean up temporary schemas. Without `MIGRATION_TEST_DATABASE_URL`, database-dependent tests are skipped; a unit-only pass does not verify the overlap constraint.

[Bitbucket Pipelines](bitbucket-pipelines.yml) defines frontend lint/typecheck/tests/build, Backend and Waitlist lint/tests, the Reservation PostgreSQL suite and authenticated HTTP smoke checks, and shared-database migration/integration checks. See the [Reservation verification commands](reservation-service/README.md#repeatable-verification) for its isolated Compose test stack and CI verifier. The pipeline does not enforce a coverage percentage; committed configuration alone does not prove a hosted run passed. The Sprint 3 results and remaining verification limits are recorded above.
