# Allocat

> Find and reserve shared campus rooms and equipment, with database protection against double booking.

![Allocat logo](alloCAT-logo.jpg)

Built by Team Enceladus for **CS3398 Software Engineering, Texas State University, Fall 2026**.

**Sprint 1:** September 21–October 2, 2026. Core booking features are integrated into `main`. Sprint 2 work is in progress on development branches, including [Reservation-service authentication/resource integration and verification](reservation-service/README.md).

[Bitbucket repository](https://bitbucket.org/cs3398-enceladus-f26/allocat) · [Jira board](https://cs3398-enceladus-f26.atlassian.net/jira/software/projects/SCRUM/boards/1) · [Demo branch: main](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/main/)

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
- [Testing and CI](#testing-and-ci)
- [Development Workflow](#development-workflow)

## Our Team

- Niraj Bhattarai
- Puspa Raj Bhattarai
- Abinash Ghimire
- Bidhan Paudel
- Kritagya Shrestha

## Project Overview

Allocat is a web application for students who need access to limited campus resources, such as study rooms, meeting rooms, laptops, projectors, and cameras. Students can browse a simulated campus catalog, filter resources to match their needs, and reserve an available time. Administrators have a separate permission level for restricted operations.

Campus resources can remain unused when reservation holders fail to arrive, even while other students are waiting. The wider project aims to recover that unused time through QR check-in, a 15-minute grace period, automatic no-show release, and waitlists. Sprint 1 establishes the authentication, catalog, and booking foundation for those later workflows.

The application uses a modular FastAPI backend, a separately runnable FastAPI Waitlist service, a React frontend, and PostgreSQL. The Waitlist service asks the backend to validate bearer tokens and resolve current account status and role. All demo accounts and catalog data are fictional; the project does not depend on university production systems.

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

QR check-in, automatic no-show release, personal reservation management/cancellation, waitlists, notifications, equipment pickup/return, and utilization analytics are future work. Existing reservation-screen text about check-in and release describes planned behavior.

## Technologies

| Technology                         | Purpose                                             |
| ---------------------------------- | --------------------------------------------------- |
| React 19, TypeScript, React Router | Frontend pages, routing, and typed components       |
| Vite 7, Tailwind CSS 4             | Development server, production build, and styling   |
| TanStack Query                     | Catalog requests, caching, and server state         |
| Python 3.12, FastAPI, Pydantic     | Backend and Waitlist APIs, request validation, and configuration |
| SQLAlchemy 2, Psycopg              | Database models, queries, and transactions          |
| PostgreSQL 16                      | Persistent data and reservation overlap constraints |
| Alembic                            | Versioned database schema migrations                |
| PyJWT, Argon2id                    | Access-token authentication and password hashing    |
| Faker                              | Repeatable fictional demo data                      |
| Docker and Docker Compose          | Local frontend, backend, Waitlist, and database environment |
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
  waitlist/
    app/                Waitlist service, account verification, and health checks
    requirements.lock   Pinned Python dependencies
    Dockerfile
    .env.example        Standalone service environment template
  frontend/
    src/
      features/         Authentication, catalog, and reservation UI
      components/       Shared application shell and components
      lib/              Shared frontend helpers
    package.json        Frontend dependencies and check scripts
    Dockerfile
  alembic/
    versions/           Database migrations
  specs/                Committed task deliverables and API contracts
  images/               Sprint review evidence
  alloCAT-logo.jpg
  alembic.ini
  docker-compose.yml
  bitbucket-pipelines.yml
  .env.example
  README.md
```

Team-facing design deliverables are committed under `specs/`. Local working documents under `docs/` are gitignored and are not required to run the repository.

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

[Bitbucket Pipelines](bitbucket-pipelines.yml) defines frontend lint/typecheck/tests/build, backend Ruff/Pytest, and a PostgreSQL migration/integration step. The current pipeline does not measure or enforce a coverage percentage. Check the pipeline result for the exact demo commit before presenting.
