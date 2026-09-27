# Allocat

> Fair and efficient allocation of shared campus resources — reservations, waitlists, check-ins, and automatic reallocation when resources go unused.

## Table of Contents
* [Description](#description)
* [General Information](#general-information)
* [Technologies](#technologies)
* [Features (First Sprint)](#features-first-sprint)
* [Planned Future Features](#planned-future-features)

---

## Shared foundation

Allocat is a modular-monolith campus resource allocation platform. This repository contains the shared Sprint 1 foundation described by [PRD.md](./PRD.md); business features are intentionally left to the feature owners.

### Stack and layout

```text
frontend/        React + TypeScript + Vite + Tailwind
backend/         FastAPI modular monolith
  app/core/       settings, database, and health endpoints
  app/modules/    feature boundaries for Sprint 1 owners
alembic/         versioned users, resources, and reservations schema changes
docker-compose.yml
bitbucket-pipelines.yml
```

## Reliable local setup

Prerequisites: Docker Desktop with Compose, Node.js 22+, and Python 3.12+.

1. Copy `.env.example` to `.env`, `frontend/.env.example` to `frontend/.env`, and `backend/.env.example` to `backend/.env`. Generate a random signing secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`, then set `JWT_SECRET` to that value in the root `.env`. Set it in `backend/.env` too if running the backend outside Docker. Do not commit either `.env` file.
2. Start the development stack:

   ```powershell
   docker compose up --build
   ```

   Open <http://localhost:5173>. The landing page calls the backend through Vite's `/api` proxy. The API is at <http://localhost:8000>, docs at <http://localhost:8000/docs>, liveness at <http://localhost:8000/health/live>, and database readiness at <http://localhost:8000/health/ready>.
   In another terminal, initialize the database and populate the demo catalog:

   ```powershell
   docker compose run --rm backend alembic upgrade head
   docker compose run --rm backend python -m app.seed
   ```

   Repeat these commands when migrations or demo fixtures change. Already-applied older versions of the edited resource migrations need the schema conversion described in `specs/scrum-56-resource-migrations.md`; an upgrade alone does not repair them.
3. Stop it with `docker compose down`. To **delete local PostgreSQL data**, use `docker compose down -v`; this is destructive.
4. Run checks:

   ```powershell
   docker compose run --rm frontend npm run lint
   docker compose run --rm frontend npm run typecheck
   docker compose run --rm frontend npm run build
   docker compose run --rm backend ruff check app tests
   docker compose run --rm backend pytest
   docker compose run --rm backend alembic upgrade head
   ```

For local development without Docker, start PostgreSQL with `docker compose up db`, install frontend dependencies with `npm ci` in `frontend/`, install `backend/requirements.lock` in a Python 3.12 virtual environment, then run `uvicorn app.main:app --reload --app-dir backend`.

### Repeatable demo data (SCRUM-57)

For a native Python setup, run `python -m alembic upgrade head` from the repository root, then `python -m app.seed` from `backend/` before using the application.

The seed command creates 20 students, two administrators, and 30 resources across six categories: individual study, group study, meeting rooms, laptops, projectors, and cameras. Categories are stored in `resources.category`, following the implemented schema. Rooms have capacity; equipment has an equipment type and no capacity. Each category includes active, maintenance, disabled, and retired examples. Availability remains derived by the booking system; this task seeds accounts and catalog data only.

- Student login: `demo.student01@example.com` (through `demo.student20@example.com`).
- Administrator login: `demo.administrator01@example.com` or `demo.administrator02@example.com`.
- Local demo password for all seeded accounts: `Allocat demo password 2026!`.

Faker is pinned and uses seed `57` by default, giving developers the same fictional names and resource details. Use `python -m app.seed --seed 123` for another repeatable variant. IDs, timestamps, and salted Argon2id hashes are database-specific; repeatability applies to fixture content. The command accepts only `APP_ENV=development` (default) or `test` and is intended for disposable local development environments.

The `demo.*@example.com` addresses listed above and `Demo <resource label> NN` names are reserved fixture keys. Rerunning restores their fixture fields and demo passwords while preserving IDs and references, including reservations. Unrelated rows are untouched. Changing the random seed updates the same fixtures rather than adding another set. All writes commit together; failures roll back the entire run. Concurrent seed commands serialize through a PostgreSQL transaction lock. Duplicate existing resource names matching a fixture cause a rollback rather than choosing an arbitrary record. Do not rename fixture keys if you want reruns to recognize those records.

Verify with `python -m pytest -c backend/pyproject.toml backend/tests -q` from the root. Set `MIGRATION_TEST_DATABASE_URL` to a local PostgreSQL URL to run the integration checks in temporary schemas; without it, database checks are skipped.

### Backend authentication

Set `JWT_SECRET` to a random value of at least 32 bytes before starting the API. A missing or short value prevents the backend from starting. The value belongs only in local environment files or deployment secrets, never in source code or the React bundle.

The backend exposes JSON endpoints `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, and protected `GET /api/v1/users/me`. Public registration creates `student` accounts only. Login returns a 30-minute bearer JWT, and `/me` loads the current active user from PostgreSQL. The response contains a decimal-string ID and never contains a password hash. The request/error shapes are specified in `specs/authentication-design.md`.

Protected backend routes can import `get_current_user` or `CurrentUser` from `app.modules.auth.dependencies`. This dependency returns the current active SQLAlchemy `User`, including the database role for SCRUM-48's role checks. Missing/invalid authentication returns `401`; role-based `403` checks belong in the shared permissions dependency.

Run the authentication tests from `backend/` with `python -m pytest tests -k auth`. Service unit tests isolate hashing and persistence; security and HTTP contract tests exercise real password hashing and JWT validation with an isolated database-session double. The PostgreSQL integration tests verify registration, canonical-email uniqueness, login, and protected access using the real repositories and migrations. Set `MIGRATION_TEST_DATABASE_URL` to a disposable PostgreSQL database to run them; otherwise they are explicitly skipped. Each integration run creates and removes its own schema. The existing PostgreSQL pipeline step runs these tests automatically.

### React authentication and first administrator

The frontend now includes registration, login, shared authentication state, and
sign-out. Sessions stay in React memory and end on reload or token expiration.
See [SCRUM-15 setup and integration notes](specs/scrum-15-authentication-ui.md)
for the protected-request helper, checks, and manual first-admin seed command.
Public registration always creates students.

## Contribution guide

Create one branch per feature area and keep commits focused. For Sprint 1, the team reviews and tests combined work, then fast-forwards working code to `main`; it does not use pull requests. Prefer rebase when a feature branch needs newer prerequisite work. Never commit `.env` files, credentials, build output, or database data.

- Python uses Ruff, type hints, `snake_case`, and `/api/v1` for future feature routes.
- TypeScript uses strict mode, ESLint, `camelCase`, and `PascalCase` React components.
- JSON uses `camelCase`; HTTP errors use FastAPI's `{"detail": ...}` shape until the team agrees on the final contract.
- Keep routers, services, and repositories separated inside each module.
- `/health/live` must not require the database; `/health/ready` must check it.

Only migrations that create an agreed business schema belong in `alembic/versions/`. Announce affected tables before creating a revision. Never edit a revision that has run on a shared database. If parallel branches create revisions from the same parent, coordinate the migration order before moving combined code to `main`. CI runs `alembic upgrade head` against PostgreSQL.

Bring updates from `main` into a feature branch with:

```powershell
git fetch origin
git rebase origin/main
```

Before feature implementation, agree on entity names, state vocabulary, endpoint paths, JSON shapes, authentication format, error shape, and migration ownership.

## Current scope

This branch includes user, resource, reservation, and allocation database models;
backend registration, login, JWT authentication, current-user lookup, shared role
checks, resource availability filtering, and reservation creation. SCRUM-15 adds
React authentication screens and context plus a manual first-admin setup command.
Catalog/booking UI, general simulated seed data, and workers remain separate work.

## Existing project description

### **Who are we working with?**

Allocat is being developed by a five-member software engineering team consisting of **Niraj Bhattarai**, **Abhinash Ghimire**, **Puspa Bhattarai**, **Kritagya Shrestha**, and **Bidhan Paudel**. The team will collaboratively design, develop, test, document, and deploy the application throughout the semester using Bitbucket for version control and Jira for project planning and task management.

### **What are we creating?**

We are creating a web-based campus resource allocation and inventory management platform that allows students to find, reserve, check in to, and manage scarce university resources. These resources may include study rooms, music practice rooms, meeting rooms, cameras, laptops, VR equipment, and other shared hardware.

Unlike a simple reservation system, Allocat will manage limited availability through an allocation system. When a requested resource is unavailable, a student may join a waitlist. If the original student does not check in within the permitted 15-minute grace period after the reservation begins, the reservation will automatically be cancelled and the resource can be offered to the next eligible student on the waitlist.

The initial version of the application will use virtual rooms, equipment, users, and reservations generated from dummy data. This will allow the team to develop and thoroughly test allocation, reservation, inventory, and waitlist behavior without requiring access to a university's production reservation system.

The backend will follow a **modular monolith** architecture: one backend application organized into clearly separated internal modules — authentication, resource management, reservations, waitlists/check-ins, and notifications. This keeps the system simple enough for a five-person student team to build and test in one semester, while the clean module boundaries allow individual components to be extracted into independent services later if the platform ever needs to scale.

### **Who are we creating it for?**

The primary users are university students who need access to limited shared campus resources.

A secondary user group consists of university staff and administrators responsible for managing rooms, equipment, inventory, maintenance, reservations, and resource utilization.

The system is initially being developed and tested using a simulated campus environment, but the architecture is intended to represent how such a platform could eventually be deployed for a real university.

### **Why are we creating it?**

Campus resources are limited, while student demand can change significantly throughout the semester. Study rooms and equipment may remain unused because students fail to arrive for reservations, while other students who need those resources are unable to access them.

Allocat aims to reduce wasted resource time by automatically releasing reservations when users fail to check in and reallocating those resources to students who are waiting.

During periods of very low usage, such as early morning hours on weekends, the system should remain lightweight. During high-demand periods such as final-exam week, it must handle heavy traffic — many students competing for the same scarce resources — without double-booking or unfair allocation. Handling that contention correctly is the core engineering challenge of this project.

The broader goal is to create a fairer and more efficient method of distributing scarce campus resources while giving university administrators better information about resource demand and utilization.

---

## **General Information**

Allocat will initially operate using a virtual campus containing simulated students, rooms, reservations, and equipment. This allows allocation scenarios such as simultaneous booking attempts, waitlists, no-shows, equipment shortages, and high-demand periods to be tested safely.

![Allocat logo](alloCAT-logo.jpg)

As the project grows, useful additional resources could include access to real university room and equipment data, university authentication systems, feedback from students and campus administrators, and access to production-level cloud infrastructure.

---

## **Technologies**

| Technology | Purpose |
| ----- | ----- |
| [**React**](https://react.dev/) | Frontend web application |
| [**TypeScript**](https://www.typescriptlang.org/) | Type-safe frontend development |
| [**Tailwind CSS**](https://tailwindcss.com/) | User-interface styling |
| [**Python**](https://www.python.org/) | Backend programming language |
| [**FastAPI**](https://fastapi.tiangolo.com/) | REST API framework for the modular backend |
| [**SQLAlchemy**](https://www.sqlalchemy.org/) | Object-relational mapper for database access |
| [**PostgreSQL**](https://www.postgresql.org/) | Persistent relational database; range types and exclusion constraints prevent overlapping reservations at the database level |
| [**Alembic**](https://alembic.sqlalchemy.org/) | Database schema migrations |
| [**Redis**](https://redis.io/) | Optional later — caching, background jobs, and short-lived offers |
| [**Docker**](https://www.docker.com/) / [**Docker Compose**](https://docs.docker.com/compose/) | Containerization and local development environment |
| [**Bitbucket**](https://bitbucket.org/product) | Source control, pull requests, and team collaboration |
| [**Bitbucket Pipelines**](https://www.atlassian.com/software/bitbucket/features/pipelines) | Continuous integration and automated testing |
| [**Jira**](https://www.atlassian.com/software/jira) | Sprint planning, user stories, issues, and task management |
| [**Pytest**](https://docs.pytest.org/) | Backend automated testing |
| [**Postman**](https://www.postman.com/) | API development and testing |
| [**k6**](https://k6.io/) | Load and concurrency testing |

The backend is a single FastAPI application organized into internal modules: Authentication/User Module, Resource/Inventory Module, Booking/Allocation Module, Waitlist/Check-In Module, and Notification Module — one deployable application with clean internal boundaries.

---

## **Features (First Sprint)**

### **1. User Authentication and Roles**

**Associated User Stories:**

- **Story 1:** As a student, I would like to register, sign in, and sign out so that I can securely access Allocat.
- **Story 2:** As an administrator, I would like access to be controlled by the user role so that restricted actions and private information remain protected.

The system will provide basic authentication for users and distinguish between student and administrator roles.

Students will use authentication to access their reservations and campus resources. Administrators will eventually receive additional permissions for managing resources and reservations.

**Used by:** Students and administrators.

---

### **2. Virtual Resource Catalog**

**Associated User Story:**

- **Story 1:** As a student, I would like to browse simulated rooms and equipment so that I can discover resources available on campus.

The system will provide a catalog containing simulated campus resources such as study rooms, music rooms, cameras, laptops, and other equipment.

Each resource will contain information such as its name, resource type, capacity when applicable, features, location, and current availability status.

The virtual resource catalog allows the team to develop and test the application before integrating real campus resources.

**Used by:** Students, administrators, the Resource Module, and the Booking Module.

---

### **3. Resource Search and Filtering**

**Associated User Story:**

- **Story 1:** As a student, I would like to filter resources by category, capacity, features, and time so that I can find an option that meets my needs.

Students will be able to browse and filter available resources according to characteristics such as resource category, capacity, equipment type, and availability.

For example, a student may search for a study room appropriate for four people instead of manually examining every available room.

**Used by:** Students.

---

### **4. Basic Resource Reservation**

**Associated User Story:**

- **Story 1:** As a student, I would like to reserve a resource for a selected period so that I have reliable access when I need it.

Students will be able to create a reservation for an available virtual resource during a selected time period.

The Booking Module will verify that the requested resource is available and prevent conflicting reservations from being created for the same resource and time period — enforced by database constraints, not only frontend checks, so two students cannot double-book the same resource even if they click "reserve" at the same moment.

The initial implementation will establish the foundation for later allocation, waitlist, cancellation, and check-in functionality.

**Used by:** Students and the Booking/Allocation Module.

---

### **5. Virtual Campus Data Generation**

**Associated User Story:**

- **Story 1:** As a student, I would like to browse simulated rooms and equipment so that I can discover resources available on campus.

The application will include test data representing virtual students, rooms, hardware equipment, and availability.

The development team will use this generated data to verify resource browsing, filtering, and basic reservations without depending on external university systems.

Future sprints will expand this test environment to simulate simultaneous booking requests, waitlists, no-shows, resource shortages, and exam-week traffic.

**Used by:** Developers, automated tests, and the application during development.

---

## **Planned Future Features**

Future iterations of Allocat are expected to introduce waitlists, automatic waitlist allocation, a 15-minute reservation check-in grace period, automatic no-show cancellation, QR-based check-in, inventory checkout and return management, user notifications, administrator resource management, resource utilization analytics, flexible resource matching, fairness policies, high-demand load handling, and extraction of heavily used modules into independent services.

These capabilities are intentionally separated from the first sprint so that the team can establish and test the core system architecture before adding more complex allocation behavior.
