# SCRUM-104 deployment guide

This is a local HTTP package, not a public deployment. Use
[compose.production.yml](../compose.production.yml) for the working loopback stack.
[compose.https.yml](../compose.https.yml) is an optional ingress overlay for a
validated host. The [SCRUM-106 hosting decision](../specs/scrum-106-hosting-decision.md)
still names no selected host.

## Configuration

Keep the Compose environment file outside the repository. Set `ENV_FILE` in your
shell to its path and `PROJECT_NAME` to the Compose project name. Supply these
required names in that file; do not commit credentials:

| Purpose | Required environment variable names |
| --- | --- |
| Backend PostgreSQL | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` |
| Reservation PostgreSQL | `RESERVATION_POSTGRES_DB`, `RESERVATION_POSTGRES_USER`, `RESERVATION_POSTGRES_PASSWORD` |
| Service database connections | `BACKEND_DATABASE_URL`, `RESERVATION_DATABASE_URL` |
| Authentication and service calls | `JWT_SECRET`, `BACKEND_INTERNAL_TOKEN`, `WAITLIST_INTERNAL_TOKEN` |

`BACKEND_DATABASE_URL` is shared by Backend and Waitlist and must select the
Backend PostgreSQL service. `RESERVATION_DATABASE_URL` must select the separate
Reservation PostgreSQL service. Each URL must use the matching database identity
and password. The two internal tokens must be distinct. `GATEWAY_PORT` is optional
and defaults to `8080`; the gateway binds only to `127.0.0.1` on that host port.
Backend, Reservation, Waitlist, the worker, and both databases publish no ports.

## Start and stop local HTTP

From the repository root, after setting `ENV_FILE` and `PROJECT_NAME` in your
shell, run:

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml up --build -d --wait
```

Open the loopback gateway at `http://127.0.0.1:` followed by `GATEWAY_PORT`, or
port `8080` when it is unset. The frontend uses same-origin `/api`; the gateway
routes Reservation and Waitlist paths to their services, other public API paths
to Backend, and blocks `/api/v1/internal` and its subpaths.

Startup follows the conditions in the Compose file:

1. Each PostgreSQL service becomes healthy before its migration job runs.
2. `backend-migrate` completes before `waitlist-migrate` runs against the shared
   Backend database. `reservation-migrate` runs against the separate Reservation
   database after `reservation-db` is healthy.
3. Backend starts after both migrations on its database complete. Reservation
   starts after its migration and Backend health pass. Waitlist starts after its
   migration and Backend and Reservation health pass.
4. `reservation-worker` starts after Reservation and Waitlist are healthy and
   runs `python -m app.worker` with an `unless-stopped` restart policy. The gateway
   waits for Backend, Reservation, and Waitlist health.

Database health means PostgreSQL accepts connections; it does not mean the schema
is current. The completed migration jobs provide that startup gate. Long-running
services use `unless-stopped`; migration jobs use `restart: "no"`. The worker
rechecks stored deadlines after a restart, but the restart policy alone does not
prove no-show timing or recovery after a host outage.

`backend_postgres_data` and `reservation_postgres_data` are distinct named volumes
scoped to the Compose project. Stop without deleting either volume:

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml down
```

Do not add `--volumes` to a stop intended to retain data. Persistent volumes are
not backups. Old demo bookings are not imported into this package.

## Optional HTTPS ingress

Only after validating a host, add `PUBLIC_HOSTNAME`, `TLS_CERT_PATH`, and
`TLS_KEY_PATH` to the private environment file. The latter two must name existing
certificate and key files on the host; the overlay mounts them read-only. A
trusted hostname-matching certificate and its renewal procedure are deployment
requirements, not outcomes of this local configuration check.

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml -f compose.https.yml up --build -d --wait
```

This overlay adds public ingress on ports 80 and 443 while the base gateway keeps
its loopback HTTP binding. The ingress redirects the configured hostname from
HTTP to HTTPS and proxies HTTPS to the gateway. To stop the overlaid stack while
retaining database volumes, use the same two files:

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml -f compose.https.yml down
```

## Local smoke evidence

Disposable projects with generated credentials and fresh project volumes were
built and removed after testing. No legacy import or demo data seed ran.

| Check through the loopback gateway | Observed result |
| --- | --- |
| Direct GET `/login` and `/my-reservations` | Both `200`, SPA HTML |
| Anonymous `/api/v1/users/me`, `/api/v1/reservations`, `/api/v1/waitlists`, `/api/v1/waitlist/me` | Each `401 AUTHENTICATION_REQUIRED` |
| `/api/v1/internal` and `/api/v1/internal/users/1` | Each `404` |
| Student registration and student/admin login | Registration `201`, both logins `200` |
| Student resource creation; administrator room creation | `403 FORBIDDEN`; `201`, test room `1` |
| Timed catalog before booking | `200`, room `1` had `isAvailable=true` |
| Student booking and My Reservations | Booking `201 CONFIRMED`, ID `1`; history `200` with that booking |
| Timed catalog and availability after booking, with `availableOnly=false` | Both `200`, room `1` had `isAvailable=false` |

The test administrator was provisioned by the trusted first-administrator command
inside a fresh disposable project because public registration creates students
only. Every HTTP request in the flow used the loopback gateway. The smoke checks
do not establish public reachability or HTTPS.

## Still unverified

The [SCRUM-106 hosting decision](../specs/scrum-106-hosting-decision.md) leaves
public DNS and IP routing, a trusted TLS certificate, certificate renewal, host
capacity and cost, ARM64 builds and runtime behavior, and restart recovery
unverified. A hosted trial must also measure worker timing and verify backup
restoration. Local HTTP and self-signed TLS configuration checks do not establish
these outcomes.
