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

## SCRUM-105 update and rollback

Run these commands from the repository root in one shell. Keep `ENV_FILE` and
`PROJECT_NAME` set as above, and choose `BACKUP_DIR` as a new, protected absolute
directory **outside** the repository. Set `TARGET_REF` to the approved release
commit. Keep the environment file, dumps, and recorded source revision outside
the repository. Require a clean checkout before switching code. Use the same
`ENV_FILE` and `PROJECT_NAME` throughout; changing either can select different
databases or volumes. If a failed command exits this shell, open a new one and
restore `ENV_FILE`, `PROJECT_NAME`, `BACKUP_DIR`, and the `dc` function before
running the rollback block.

```sh
set -e
test -n "$ENV_FILE" && test -n "$PROJECT_NAME" && test -n "$TARGET_REF"
test -f "$ENV_FILE" && test -z "$(git status --porcelain)"
git cat-file -e "$TARGET_REF^{commit}"
case "$BACKUP_DIR" in /*) ;; *) echo 'BACKUP_DIR must be absolute' >&2; exit 1;; esac
case "$BACKUP_DIR" in "$PWD"/*) echo 'Keep backups outside the repository' >&2; exit 1;; esac
umask 077
mkdir -m 700 "$BACKUP_DIR" # Must not already exist.
git rev-parse HEAD > "$BACKUP_DIR/source-ref"
dc() { docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml "$@"; }
```

Arrange a maintenance window and block other clients from the loopback gateway.
Prepare a dedicated test student and a free resource with a unique category
through the normal gateway before the pause. Retain their credentials, resource
ID, and category outside the repo.
If the optional HTTPS overlay is in use, stop `https-ingress` with both Compose
files and keep it stopped until validation passes:

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml -f compose.https.yml stop https-ingress
```

Pause every application process that can accept or initiate writes; leave the
two databases running:

```sh
dc stop gateway reservation-worker waitlist reservation backend
dc ps
```

Confirm those five services are stopped. Then make **both** custom-format dumps.
The Backend dump contains Backend users/resources **and Waitlist data**, including
`waitlist_alembic_version`; the separate Reservation dump contains bookings and
allocations. Neither volume is a backup. Record read-only counts and revisions
from the same paused state for later comparison:

```sh
dc exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT (SELECT version_num FROM alembic_version), (SELECT version_num FROM waitlist_alembic_version), (SELECT count(*) FROM users), (SELECT count(*) FROM resources), (SELECT count(*) FROM waitlist_entries)"' > "$BACKUP_DIR/backend-baseline.txt"
dc exec -T reservation-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT (SELECT version_num FROM alembic_version), (SELECT count(*) FROM reservations), (SELECT count(*) FROM resource_allocations)"' > "$BACKUP_DIR/reservation-baseline.txt"
```

```sh
dc exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$BACKUP_DIR/backend.dump"
dc exec -T reservation-db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$BACKUP_DIR/reservation.dump"
test -s "$BACKUP_DIR/backend.dump" && test -s "$BACKUP_DIR/reservation.dump"
dc exec -T db pg_restore --list < "$BACKUP_DIR/backend.dump" > /dev/null
dc exec -T reservation-db pg_restore --list < "$BACKUP_DIR/reservation.dump" > /dev/null
dc exec -T db pg_restore --file=/dev/null < "$BACKUP_DIR/backend.dump"
dc exec -T reservation-db pg_restore --file=/dev/null < "$BACKUP_DIR/reservation.dump"
shasum -a 256 "$BACKUP_DIR/backend.dump" "$BACKUP_DIR/reservation.dump" > "$BACKUP_DIR/SHA256SUMS"
shasum -a 256 -c "$BACKUP_DIR/SHA256SUMS"
```

Stop if any dump or check fails. These checks read both archives without changing
either database; a separate restore rehearsal is still needed to prove a full
recovery. Retain the protected dumps and the original environment file. With
other clients still blocked, switch code and rebuild the gateway **with its
dependencies, but without the worker**, without deleting volumes:

```sh
git switch --detach "$TARGET_REF"
dc up --build -d --wait gateway
dc ps -a reservation-worker # Confirm it is still stopped.
```

Compose starts Backend, Reservation, Waitlist, their migration jobs, and both
databases because `gateway` depends on them. `reservation-worker` is a separate
service and stays stopped. Keep the external maintenance gate in place while
the operator uses the loopback gateway for validation.

Both shared-database migration histories must reach their own heads. Run the
read-only checker from the release checkout inside a one-off Backend migration
image, with the repository mounted read-only. Also inspect Reservation's head.
All three migration jobs must have exited successfully before the gateway smoke
check. A healthy PostgreSQL server or `SELECT 1` cannot establish this.

```sh
dc ps -a
dc run --rm --no-deps -v "$PWD:/repo:ro" -w /repo backend-migrate python ci/check_shared_migration_heads.py
dc run --rm --no-deps reservation-migrate python -m alembic current
dc run --rm --no-deps reservation-migrate python -m alembic heads
GATEWAY_URL="http://$(dc port gateway 80)"
export GATEWAY_URL
```

Require Reservation's `current` and `heads` output to match. Through the
loopback gateway, use a dedicated student account and a free test resource
created by an administrator. The following smoke check prompts for the student's
credentials and resource ID, then checks both catalog paths before and after a
future booking. Only the operator should be able to reach the gateway during
this check; the test booking remains if the release is accepted.

```sh
python3 - <<'PY'
import getpass, json, os, urllib.parse, urllib.request
from datetime import UTC, datetime, timedelta

base = os.environ['GATEWAY_URL']
email = input('Test student email: ')
password = getpass.getpass('Test student password: ')
resource_id = input('Free test resource ID: ').strip()
category = input('Unique test resource category: ').strip()

def call(path, token=None, body=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=headers)) as response:
        return response.status, json.load(response)

status, login = call('/api/v1/auth/login', body={'email': email, 'password': password})
assert status == 200
token = login['accessToken']
start = (datetime.now(UTC) + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
end = start + timedelta(hours=1)
window = {'startTime': start.isoformat(), 'endTime': end.isoformat()}
query = urllib.parse.urlencode({**window, 'availableOnly': 'false', 'category': category})
paths = ('/api/v1/resources', '/api/v1/resources/availability')

def check_availability(expected):
    for path in paths:
        status, result = call(path + '?' + query, token)
        matches = [item for item in result['items'] if str(item['id']) == resource_id]
        assert status == 200 and len(matches) == 1 and matches[0]['isAvailable'] is expected

check_availability(True)
status, booking = call('/api/v1/reservations', token, {'resourceId': int(resource_id), **window})
assert status == 201 and booking['status'] == 'CONFIRMED'
status, history = call('/api/v1/reservations', token)
assert status == 200 and booking['id'] in [item['id'] for item in history['items']]
check_availability(False)
print('Booking', booking['id'], 'confirmed; history and both catalog paths passed')
PY
```

After all migration and authenticated checks pass, start the worker and confirm
it is running. If the optional HTTPS overlay was in use, start its ingress with
both Compose files. Keep the external maintenance gate in place until the
worker and, when applicable, the HTTPS ingress have started successfully; then
admit normal clients.

```sh
dc up --build -d --wait reservation-worker
dc ps reservation-worker
```

If the HTTPS overlay was in use, then run:

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml -f compose.https.yml up -d --wait https-ingress
```

If any migration, authenticated, worker, or ingress check fails, keep other
clients blocked and roll back **both code and both databases**. This discards
writes made after the backups, including the smoke booking. Check the recorded
source revision and backup checksums, then stop the stack without deleting its
volumes. Start only the databases, replace each database with its own dump, and
rebuild the saved
code revision with the original `ENV_FILE` and `PROJECT_NAME`:

```sh
shasum -a 256 -c "$BACKUP_DIR/SHA256SUMS"
dc down
git switch --detach "$(cat "$BACKUP_DIR/source-ref")"
dc up -d --wait db reservation-db
dc exec -T db sh -c 'dropdb -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
dc exec -T reservation-db sh -c 'dropdb -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
dc exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error --no-owner --no-acl' < "$BACKUP_DIR/backend.dump"
dc exec -T reservation-db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error --no-owner --no-acl' < "$BACKUP_DIR/reservation.dump"
dc up --build -d --wait gateway
dc ps -a reservation-worker # Confirm it is still stopped.
dc run --rm --no-deps backend-migrate python -m alembic -c /app/alembic.ini current
dc run --rm --no-deps backend-migrate python -m alembic -c /app/alembic.ini heads
dc run --rm --no-deps waitlist-migrate python -m alembic -c /app/alembic.ini current
dc run --rm --no-deps waitlist-migrate python -m alembic -c /app/alembic.ini heads
dc run --rm --no-deps reservation-migrate python -m alembic -c /app/alembic.ini current
dc run --rm --no-deps reservation-migrate python -m alembic -c /app/alembic.ini heads
# Require current to match heads separately for all three histories.
```

The targeted gateway start again brings up its dependencies but leaves the
worker stopped. Before reopening writes, compare the restored account, booking,
Waitlist, and catalog baselines with the pre-update records through the gateway.
Re-run the two read-only baseline queries above and compare their output with
the saved files. Then start the worker and, if used, HTTPS ingress. Retain the
external maintenance gate until both starts and the restored checks succeed:

```sh
dc up --build -d --wait reservation-worker
dc ps reservation-worker
```

If the HTTPS overlay was in use, then run:

```sh
docker compose --env-file "$ENV_FILE" -p "$PROJECT_NAME" -f compose.production.yml -f compose.https.yml up -d --wait https-ingress
```

The team decision still excludes old demo bookings; this release procedure does
not import them.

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

For SCRUM-105, a separate disposable `compose.production.yml` project used
generated credentials and fresh named volumes. A student booking through the
loopback gateway was `201 CONFIRMED`, ID `1`, for room `1`. After `down` without
`--volumes` and `up --build` with the same project and credentials, login and
history returned `200`; the booking ID, status, resource, and time window were
unchanged. Both catalog paths returned `200` and `isAvailable=false` for its
slot. Backend stayed at `0002_reservations_allocations`, Waitlist at
`0002_waitlist_operations`, and the Reservation worker process was running.
The disposable project and both volumes were then removed. This establishes
local Compose restart persistence, not recovery from a host outage.

## Still unverified

The [SCRUM-106 hosting decision](../specs/scrum-106-hosting-decision.md) leaves
public DNS and IP routing, a trusted TLS certificate, certificate renewal, host
capacity and cost, ARM64 builds and runtime behavior, and host-outage recovery
unverified. A hosted trial must also measure worker timing and verify backup
restoration. Local HTTP and self-signed TLS configuration checks do not establish
these outcomes.
