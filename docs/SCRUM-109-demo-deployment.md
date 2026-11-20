# SCRUM-109 — Google Cloud demo deployment

**Accepted demo endpoint:** the current Cloudflare Quick Tunnel URL. The URL can
change when its process restarts. See [temporary tunnel](#temporary-cloudflare-quick-tunnel)
for the last verified URL and how to recover it. The configured
[direct HTTPS URL](https://allocat.35.225.223.14.sslip.io) remains unverified from
outside the VM.

The November 20, 2026 deployment record identifies `892bc9b` as the application
revision deployed from a tracked Git archive. It remains the live application
revision. Commit `2c232fc` versions the previously deployed HTTPS and startup
configuration. The staged candidate `a752c11` includes SCRUM-105 (`cc2c1be`)
and the rebased SCRUM-109 commits. See the [release decision](#release-decision)
and the separate rehearsal evidence below.

## Release decision

Read-only source and Docker build-input inspection compared deployed
`892bc9b` with staged candidate `a752c11`. The application and worker source,
Dockerfiles, dependency locks, production Compose and nginx routing, worker
startup configuration, and all three Alembic histories are unchanged. The
candidate's production Compose file, demo overlay, Caddyfile, and systemd unit
match the checksums previously recorded for the deployed files.

SCRUM-105 adds tests, CI checks, and release documentation. The added gateway
test enters the frontend build stage via `COPY . .`. It is outside the
TypeScript build inputs, and the pinned Tailwind check found that it generates
no additional CSS. The nginx image copies the built `dist` assets and its
configuration.

The comparison superseded the earlier maintenance proposal for this candidate.
Keep the live application on `892bc9b`. No live cutover, service rebuild, or
migration was performed for `a752c11`. The upgrade and rollback procedure
below remains available for a future change that affects the runtime.

## Host and billing

- Google Cloud project `project-267e99a3-ea64-4c61-a98` hosts the `allocat-demo`
  VM in `us-central1-f`. The deployment record lists Ubuntu 24.04 LTS amd64, an
  `e2-standard-2` machine with 2 vCPUs and 8 GB RAM, and a 30 GB balanced
  persistent boot disk.
- Google Cloud offers eligible new customers $300 of trial credit for 90 days.
  Trial resources stop when the credit runs out or the trial expires unless the
  billing account has been upgraded. Resources and data can subsequently be
  deleted. Keep this demo on trial billing. The deployment record lists an
  estimated $51.92 per month for compute and disk, excluding networking and
  optional services, and a trial expiration of February 19, 2027 as displayed
  at signup. Check the billing dashboard and export backups before either limit
  is reached. [Google Cloud Free Trial limits](https://docs.cloud.google.com/free/docs/free-cloud-features)
- The external IP address `35.225.223.14` is ephemeral. Stopping and starting
  the VM in Compute Engine can assign a new IP. The hostname embeds that IP,
  so a change requires a new hostname in the Caddyfile, a new shared demo URL,
  and fresh certificate issuance. Stopping the Compose stack keeps the VM
  running. The recorded guest reboot kept its address. `sslip.io` is a
  third-party DNS dependency for this demo. [Compute Engine IP behavior](https://docs.cloud.google.com/compute/docs/instances/suspend-stop-reset-instances-overview)
- The deployment record says the VM has no attached service account. Public HTTP
  and HTTPS are enabled. SSH uses the operator's authorized key. SSH firewall
  restriction and external monitoring remain operational follow-up work.

After Oracle A1 creation failed for capacity in Phoenix AD-1, AD-2, and AD-3,
Bidhan Paudel confirmed the existing trial-funded Google Cloud VM and Cloudflare
Quick Tunnel as the accepted setup for the SCRUM-109 demo in his November 20,
2026 review. This exception applies to the trial-funded demo. Keep the account
on trial billing. [PR #58 review decision](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/58#comment-907480978)

**Owner:** Puspa Raj Bhattarai owns the demo URL, trial monitoring, and paired
off-VM database backups. Puspa verifies and shares the current URL after a
restart, checks remaining credits and the trial end date before demos and
releases, and exports and verifies both databases before a release or before
the earlier of credit exhaustion and trial expiry. If the demo must outlast
the trial, arrange another approved free host or retire the demo after taking
the final paired backup. See [Back up and restore](#back-up-and-restore).

## Runtime and persistent data

[compose.production.yml](../compose.production.yml) runs two PostgreSQL databases,
ordered migration jobs, Backend, Reservation, Waitlist, the independent
reservation worker, and the nginx gateway. Backend and Waitlist share the
`db` database. Reservation uses `reservation-db`. Both database services
are reachable on the Compose network and publish no host ports. The gateway's
optional host port binds to loopback only.

[compose.demo.yml](../compose.demo.yml) publishes Caddy on ports 80 and 443 and
starts it after the gateway. Caddy mounts the root [Caddyfile](../Caddyfile)
read-only and proxies the configured hostname to `gateway:81` over the Compose
network. Nginx sets `X-Forwarded-Proto: https` for requests on port 81, preserving
the original client scheme after Caddy terminates TLS. The frontend uses
same-origin `/api`, and nginx returns 404 for internal API routes. Caddy
automatically redirects HTTP to HTTPS and manages certificates when DNS resolves
to the VM and public ports 80 and 443 are reachable.
[Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

| Named volume | Purpose |
| --- | --- |
| `backend_postgres_data` | Backend and Waitlist database |
| `reservation_postgres_data` | Reservation database |
| `demo_caddy_data` | Caddy certificate and TLS state at `/data` |
| `demo_caddy_config` | Caddy configuration state at `/config` |

Keep the Compose project name `allocat-demo` so releases use the existing
project-scoped volumes. The volumes survive a stack stop and container
replacement. Loss of the VM's disk or trial resources can still require an
off-host backup.

## Private runtime configuration

Create `production.env` on the VM with mode `0600` in
`/home/allocatdeploy/allocat-demo`. Keep the values and authorized SSH
credentials in protected storage outside the repository. The production Compose
file requires these variables. [Production Compose file](../compose.production.yml)

| Purpose | Required variable names |
| --- | --- |
| Backend and Waitlist database | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` |
| Reservation database | `RESERVATION_POSTGRES_DB`, `RESERVATION_POSTGRES_USER`, `RESERVATION_POSTGRES_PASSWORD` |
| Application database URLs | `BACKEND_DATABASE_URL`, `RESERVATION_DATABASE_URL` |
| JWT signing and internal authentication | `JWT_SECRET`, `BACKEND_INTERNAL_TOKEN`, `WAITLIST_INTERNAL_TOKEN` |

The database URLs must match the corresponding database credentials and point to
the Compose service names `db` and `reservation-db`. The optional
`GATEWAY_PORT` sets the loopback gateway port and defaults to `8080`.

## Initial setup

1. Provision the Linux VM with Docker Engine, the Compose plugin, and systemd.
   Allow inbound TCP 80 and 443 and restrict SSH to authorized operators.
2. Extract the approved tracked application archive into
   `/home/allocatdeploy/allocat-demo`. Verify that `compose.production.yml`,
   `compose.demo.yml`, and `Caddyfile` are in that directory and the Caddyfile
   uses the current hostname. For an archive predating `2c232fc`, supply the
   reviewed HTTPS files and systemd unit separately. Provision `production.env`
   privately with the required variables.
3. On the VM, use this helper in the operator shell for the commands below.
   Validate the model quietly and build the application images before starting
   the service.

   ```sh
   cd /home/allocatdeploy/allocat-demo
   demo_compose() {
     sudo /usr/bin/docker compose --env-file production.env -p allocat-demo \
       -f compose.production.yml -f compose.demo.yml "$@"
   }

   demo_compose config --quiet
   demo_compose build
   ```
4. Install the reviewed unit and start the stack. Check the service and Compose
   status after startup.

   ```sh
   sudo install -m 0644 deployment/systemd/allocat-demo.service \
     /etc/systemd/system/allocat-demo.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now allocat-demo
   sudo systemctl status allocat-demo
   demo_compose ps
   ```

[allocat-demo.service](../deployment/systemd/allocat-demo.service) orders startup
after Docker and the network-online target. The oneshot command
`up -d --wait --wait-timeout 240` waits for running or healthy services, within
systemd's 300-second startup timeout. The unit stays active after the command
exits so systemd can run `compose stop` on shutdown. Its stop timeout is
120 seconds.

## Release or update

For a future runtime change, successfully rehearse the upgrade and
coordinated rollback from the saved source release using disposable copies of
both databases. Use a separate Compose project, private test configuration,
and isolated host or network with test-only ingress. Record the migration,
retained-data, API, worker, and HTTPS results for both directions. Repeat the
rehearsal if the approved candidate changes.

1. Verify and record the full deployed source revision and the approved
   candidate revision on the operator's machine. Prepare the candidate archive
   with `git archive --format=tar --output=allocat-demo.tar <approved-revision>`
   and extract it into a separate release directory. Record both archive checksums
   and retain the verified source archive and its matching Compose overlay,
   Caddyfile, and systemd unit. The live `892bc9b` archive predates the tracked
   ingress and unit files.
2. Set a maintenance window. Close and verify both public entry paths using
   the [maintenance gate procedure](#close-both-public-entry-paths). Reserve
   loopback access for the operator. In one shell on the host, use the
   `demo_compose` helper from the fixed working directory. Before pausing
   writes, record known demo account, resource, waitlist, and booking IDs,
   states, and time windows for the read checks. Follow the paired backup
   procedure below. Confirm that Caddy (`demo-https`),
   `reservation-worker`, and all other application services are stopped before
   taking the dumps. Keep the systemd unit stopped during migration and
   verification. In the protected backup directory, record the full source and
   candidate revisions supplied in `source_revision` and `candidate_revision`.

   ```sh
   test -n "$source_revision" && test -n "$candidate_revision" &&
     test -n "$backup_dir" && test -d "$backup_dir" &&
     printf '%s\n' "$source_revision" > "$backup_dir/source-ref" &&
     printf '%s\n' "$candidate_revision" > "$backup_dir/candidate-ref"
   ```
3. Put the reviewed candidate files in `/home/allocatdeploy/allocat-demo` and
   keep the private `production.env`, the current hostname, and project
   `allocat-demo`. Preserve `backend_postgres_data`, `reservation_postgres_data`,
   `demo_caddy_data`, and `demo_caddy_config`. If the reviewed unit changes,
   install it and reload systemd while the unit is still stopped.
4. Start only the loopback gateway and its dependencies. Compose waits for the
   Backend database, runs `backend-migrate`, then runs `waitlist-migrate` on that
   shared database. `reservation-migrate` runs independently after the separate
   Reservation database is healthy. The dependent APIs and gateway wait for
   their migration and health conditions. Neither Caddy nor the worker is a
   gateway dependency.

   ```sh
   demo_compose config --quiet &&
     demo_compose build &&
     demo_compose up -d --wait --wait-timeout 240 gateway &&
     demo_compose ps -a backend-migrate waitlist-migrate reservation-migrate demo-https reservation-worker
   ```

### Close both public entry paths

The direct path reaches Caddy on public ports 80 and 443. The Quick Tunnel
connects outbound to Cloudflare and forwards to `gateway:81` on the Docker
network. The tunnel remains an entry path when Caddy is stopped or inbound
HTTP and HTTPS are blocked.

Before the maintenance window, establish a working external verification path
for the original hostname. The Mac's existing interception makes a failed
direct probe from that connection insufficient evidence of a closed gate.
Cloud firewall permissions, effective policy precedence, and the VM-only
maintenance tag's uniqueness still need verification. The proposed host
`nftables` rule passed check-only validation and neither gate has been applied.

After maintenance approval, close the direct path with the reviewed VPC and
host gates. Stop the temporary tunnel and confirm its container reports
`false` for `.State.Running`. If the container was removed, confirm its absence.

```sh
sudo -n /usr/bin/docker stop allocat-scrum109-quick-tunnel
sudo -n /usr/bin/docker inspect --format '{{.State.Running}}' allocat-scrum109-quick-tunnel
```

Verify both closures from outside the VM before switching releases. Confirm
fresh connections to public ports 80 and 443 are blocked from a path that could
reach the direct endpoint before gating. Probe the previously working tunnel
URL separately and confirm it can no longer serve Allocat. Cloudflare can still
resolve the hostname and return an edge error after the tunnel stops. Keep the
direct gates active and the tunnel stopped through migration, verification, and
any rollback. If either closure is unverified, halt before switching releases.

### Verify the gated stack

Require all three migration jobs to have exited successfully. Confirm Caddy
and the worker are still stopped. On the SCRUM-105 candidate, run the read-only
shared-database checker from the release directory inside the Backend migration
image. It checks `alembic_version` and `waitlist_alembic_version` independently.

```sh
demo_compose run --rm --no-deps -v "$PWD:/repo:ro" -w /repo backend-migrate \
  python ci/check_shared_migration_heads.py
```

Verify that `current` matches `heads` for each owning migration image below.
Use these commands for the source release during rollback as well. The original
`892bc9b` archive does not include the shared-database checker.

```sh
demo_compose run --rm --no-deps backend-migrate python -m alembic -c /app/alembic.ini current &&
  demo_compose run --rm --no-deps backend-migrate python -m alembic -c /app/alembic.ini heads &&
  demo_compose run --rm --no-deps waitlist-migrate python -m alembic current &&
  demo_compose run --rm --no-deps waitlist-migrate python -m alembic heads &&
  demo_compose run --rm --no-deps reservation-migrate python -m alembic current &&
  demo_compose run --rm --no-deps reservation-migrate python -m alembic heads
```

Run `capture_baseline "$backup_dir/verification"` using the helper below.
Compare retained row counts and selected records with the backup baseline
before creating the smoke booking. Compare the recorded revisions with the
expected heads for the release being verified. Use the loopback gateway for
the API checks.

```sh
gateway_address=$(demo_compose port gateway 80) &&
  test -n "$gateway_address" &&
  export GATEWAY_URL="http://$gateway_address"
```

- Authenticate as an authorized test user. Check the retained account, catalog
  resource, waitlist entry, and booking history against the pre-update record
  IDs, state, and time window. Use `/api/v1/users/me`, `/api/v1/resources`,
  `/api/v1/waitlist/me`, and `/api/v1/reservations` for those reads.
- Use a dedicated student and a free test resource for the authenticated smoke
  flow. For the same future slot, require `isAvailable=true` from both
  `/api/v1/resources` and `/api/v1/resources/availability` before the booking.
  Require `201 CONFIRMED` from `POST /api/v1/reservations` and the new booking in
  `GET /api/v1/reservations`. Query both catalog endpoints again with
  `availableOnly=false` and require `isAvailable=false` for that resource.
  Keep credentials out of verification logs. The scripted flow is in the
  [SCRUM-105 release guidance](SCRUM-104-deployment-guide.md#scrum-105-update-and-rollback).

### Resume the service

After migration, retained-record, and loopback API checks pass, start
`allocat-demo` through systemd to start the worker and Caddy and return the full
stack to service management. Use the same verified files and images. The full
Compose startup can rerun the migration jobs against heads already verified.
Keep both public paths closed while confirming successful startup, the running
worker, and HTTPS and HTTP redirect behavior for the expected hostname over
loopback. Recheck both closures externally before lifting the direct gate,
then verify direct public access using normal DNS and certificate validation.
Leave the temporary tunnel stopped unless separately approved to start it.
Record the deployed revision and results.

```sh
sudo systemctl start allocat-demo &&
  sudo systemctl status allocat-demo &&
  demo_compose ps -a backend-migrate waitlist-migrate reservation-migrate demo-https reservation-worker
```

### Coordinated rollback

If verification fails, keep the direct gates active and the tunnel stopped.
Stop the systemd unit and the Compose project explicitly to cover services
started outside systemd. Confirm that Caddy, the worker, and application
services are stopped. Keep all four
named volumes. Check the recorded source and candidate revisions and verify
both dump checksums before replacing either database.

```sh
sudo systemctl stop allocat-demo &&
  demo_compose stop &&
  test -n "$backup_dir" &&
  cat "$backup_dir/source-ref" "$backup_dir/candidate-ref" &&
  (cd "$backup_dir" && sha256sum -c SHA256SUMS)
```

Verify the saved archive checksum and restore the application revision recorded
in `source-ref` with the matching private configuration, ingress files, and unit.
Keep the same deployment path, project, and volumes. Reload systemd if the unit
was replaced. Start only `db` and `reservation-db`, recreate their application
databases under their original roles, and restore the matching pair of dumps.
This replaces post-backup writes, including the candidate smoke booking.
Confirm the target project, database names, and approved recovery point first.

```sh
demo_compose up -d --wait --wait-timeout 120 db reservation-db &&
  demo_compose exec -T db sh -ec 'dropdb -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" -T template0 "$POSTGRES_DB"' &&
  demo_compose exec -T reservation-db sh -ec 'dropdb -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" -T template0 "$POSTGRES_DB"' &&
  demo_compose exec -T db sh -ec 'exec pg_restore --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$backup_dir/backend.dump" &&
  demo_compose exec -T reservation-db sh -ec 'exec pg_restore --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$backup_dir/reservation.dump"
```

Stop if either restore fails. With the saved release, repeat the targeted
gateway build and startup, then verify all three histories with its owning
migration images. Compare the restored baseline files and read-only API results
with the pre-update records before running the booking and catalog smoke flow.
Follow [Resume the service](#resume-the-service) only after the rollback checks
pass.
If using a new operator shell, restore `backup_dir` and the helper definitions
from the same release procedure before running the rollback commands.

## Restart or stop

```sh
sudo systemctl restart allocat-demo
sudo systemctl status allocat-demo
demo_compose ps
```

Run `sudo systemctl stop allocat-demo` to stop the stack and retain all named
volumes. Keep the volumes in place when stopping or updating the stack.

## Back up and restore

Take a paired backup before a release or trial expiry. During a maintenance
window, stop the systemd unit and the Compose stack to quiesce all application
writes. Start only the two database services. Run the commands in order and
stop if any fails.

```sh
umask 077
backup_dir=$(mktemp -d "$HOME/allocat-backup.XXXXXXXX") &&
  sudo systemctl stop allocat-demo &&
  demo_compose stop &&
  demo_compose up -d --wait --wait-timeout 120 db reservation-db &&
  demo_compose ps -a demo-https reservation-worker gateway backend reservation waitlist
```

Confirm the listed services are stopped. Record read-only row counts and all
three migration versions in the same quiesced state as the dumps. The Backend
dump includes both Backend and Waitlist data and their migration histories.

```sh
capture_baseline() {
  demo_compose exec -T db sh -ec 'exec psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -Atc "$1"' sh \
    'SELECT (SELECT version_num FROM alembic_version), (SELECT version_num FROM waitlist_alembic_version), (SELECT count(*) FROM users), (SELECT count(*) FROM resources), (SELECT count(*) FROM waitlist_entries)' \
    > "$1-backend.txt" &&
  demo_compose exec -T reservation-db sh -ec 'exec psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -Atc "$1"' sh \
    'SELECT (SELECT version_num FROM alembic_version), (SELECT count(*) FROM reservations), (SELECT count(*) FROM resource_allocations)' \
    > "$1-reservation.txt"
}

capture_baseline "$backup_dir/before" &&
  demo_compose exec -T db sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    > "$backup_dir/backend.dump" &&
  demo_compose exec -T reservation-db sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    > "$backup_dir/reservation.dump" &&
  test -s "$backup_dir/backend.dump" && test -s "$backup_dir/reservation.dump" &&
  demo_compose exec -T db pg_restore --list < "$backup_dir/backend.dump" > /dev/null &&
  demo_compose exec -T reservation-db pg_restore --list < "$backup_dir/reservation.dump" > /dev/null &&
  (cd "$backup_dir" && sha256sum backend.dump reservation.dump > SHA256SUMS && sha256sum -c SHA256SUMS)
```

Verify both dumps using the restore check below. For a release, add the source
and candidate revision records from step 2 before transferring the backup set.
Use `scp` over authorized SSH and keep the pair, `SHA256SUMS`, baseline,
revisions, and date in protected off-host storage. Retain the matching private
configuration separately. If this is a backup-only window, run
`sudo systemctl start allocat-demo` to resume the same release. For an update,
keep the unit stopped and proceed with the gated gateway startup.

For a restore check, point `backup_dir` at the paired dumps and use a fresh
disposable project name. Start only the database services so the target
databases are empty before the restore.

```sh
restore_project="allocat-demo-restore-$(date -u +%Y%m%d%H%M%S)"
restore_compose() {
  sudo /usr/bin/docker compose --env-file production.env -p "$restore_project" \
    -f compose.production.yml -f compose.demo.yml "$@"
}

(cd "$backup_dir" && sha256sum -c SHA256SUMS) &&
  restore_compose up -d --wait --wait-timeout 120 db reservation-db &&
  restore_compose exec -T db sh -ec 'exec pg_restore --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    < "$backup_dir/backend.dump" &&
  restore_compose exec -T reservation-db sh -ec 'exec pg_restore --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    < "$backup_dir/reservation.dump"
```

Check both restore exit statuses and compare key records and counts against
the backup inventory. Remove only the verified disposable project and its
volumes when the check is complete. For actual recovery, restore both verified
dumps on a clean recovery host with the intended revision and private settings.
Use `demo_compose` in place of `restore_compose` there and restore into the
empty database services before starting `allocat-demo`. Verify migrations,
health, records, and HTTPS before directing users to the recovered deployment.
Retain the source volumes and backup until recovery is accepted.
[PostgreSQL 16 restore reference](https://www.postgresql.org/docs/16/app-pgrestore.html)

## Recorded deployment checks

The original local guide records the following November 20, 2026 results from
the user's Mac and the demo VM. These are reports from that deployment session.

- The stack used fresh demo databases. It created one demo administrator,
  two fictional students, and three resources through the administrator API.
- Caddy obtained a trusted Let's Encrypt certificate and redirected HTTP to
  HTTPS. Public HTTPS returned 200 for `/login` and `/my-reservations`,
  401 for unauthenticated user, reservation, and both waitlist route families,
  and 404 for root and nested internal API routes.
- Student registration, administrator and student login, and current-user
  retrieval succeeded. Student resource creation returned 403. Administrator
  resource creation and booking returned 201. An overlapping booking by another
  student returned 409.
- Reservation and catalog reads, and waitlist joining and listing, succeeded.
  Submitting QR payload `room:2` changed an eligible reservation to ACTIVE.
  The independent worker changed an overdue fixture to NO_SHOW 7.519024 seconds
  after its check-in deadline. Those runtime checks used controlled fixtures.
- A guest reboot restarted the stack through systemd. Public HTTPS and
  administrator login recovered, and the databases retained three users, three
  resources, and three reservations. The record attributes roughly 90 seconds
  of shutdown delay to the Google OSConfig agent.
- A point-in-time manual dump and restore recovered three users, three resources,
  and three reservations in disposable databases. The record says the
  temporary databases were removed and the dumps were retained in protected
  off-host storage. It also notes VM disk snapshots from the creation defaults.
  Scheduled SQL backups and external worker alerting were outside these checks.
- The recorded tracked source archive SHA-256 is
  `74d43753db6d7ad7cca121f2d3494493902616cc847cd8cf2d5b8a866ab53266`.

## Public access troubleshooting

### Direct sslip.io path

The live application revision remains `892bc9b`. Google and Cloudflare DNS
both returned `35.225.223.14` for the direct hostname, matching the VM's current
public IP. Neither resolver returned an AAAA or CNAME record. On the VM, Caddy
returned an HTTP `308` redirect and HTTPS `200` for `/login` over loopback. The
Let’s Encrypt certificate matched the original hostname and its chain verified.

From the Mac, HTTP returned a `302` to a Charter/Cujo security warning. HTTPS
failed with curl exit `35` and a TLS protocol-version alert, both with normal DNS
and with `curl --resolve` using the correct hostname and certificate validation.
During synchronized probes the VM saw the TCP handshakes complete on both
ports, followed by client-side resets with zero payload bytes. This supports
interception on the Mac’s network path before the HTTP request or TLS handshake
reached Caddy. The loopback result establishes origin health. Direct public
access still needs an external verification path.

### Temporary Cloudflare Quick Tunnel

Current demo URL recovered after the November 20, 2026 restart:
[https://suggestions-investigate-opinion-sufficient.trycloudflare.com/login](https://suggestions-investigate-opinion-sufficient.trycloudflare.com/login).
The separate container `allocat-scrum109-quick-tunnel` forwards to
`http://gateway:81` on `allocat-demo_default`. It publishes no host ports and
has no automatic restart policy. The deployed application and its services
were unchanged when the tunnel started.

- Before the restart, the Mac reached the first tunnel URL with normal DNS
  and certificate-verified HTTPS. The login page and an existing demo account
  login returned `200`. The authenticated
  account, catalog, reservation, and waitlist endpoints also returned `200`.
  The anonymous account endpoint returned `401` and the internal API returned
  `404`.

Quick Tunnels are temporary, have no uptime guarantee, and do not support
Server-Sent Events (SSE). No SSE use was found in `892bc9b`. Cloudflare limits
each Quick Tunnel to 200 requests in flight. The URL can change whenever the
tunnel process restarts, including when the container is recreated. Anyone
with the current URL can reach the public pages, and application authentication
still protects the authenticated endpoints. [Cloudflare Quick Tunnel limits](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

The Cloudflare Quick Tunnel is the accepted demo endpoint for SCRUM-109. The
configured direct URL remains a separate path for future verification.

#### Recover the temporary demo URL

Run these commands on the VM after the gateway is healthy and the tunnel is
approved for use. First confirm the existing Compose network and start the
named tunnel container if it is stopped.

```sh
sudo -n /usr/bin/docker network inspect allocat-demo_default >/dev/null
sudo -n /usr/bin/docker inspect --format '{{.State.Status}}' allocat-scrum109-quick-tunnel
sudo -n /usr/bin/docker start allocat-scrum109-quick-tunnel
```

If the container was removed, recreate it with the deployed image digest.
This requires the pinned image to be present locally. Then run the start
command above.

```sh
sudo -n /usr/bin/docker create --pull=never \
  --name allocat-scrum109-quick-tunnel \
  --network allocat-demo_default --restart=no \
  cloudflare/cloudflared@sha256:e613aadbc2d9511785d2e67a86b0c8ac18dd63a3f9af0d06faf04cbfdcb35f2d \
  tunnel --no-autoupdate --url http://gateway:81
```

Read the URL from the current process's logs. If it has not appeared yet,
wait for tunnel registration and repeat the log command.

```sh
started_at=$(sudo -n /usr/bin/docker inspect --format '{{.State.StartedAt}}' allocat-scrum109-quick-tunnel) &&
sudo -n /usr/bin/docker logs --since "$started_at" allocat-scrum109-quick-tunnel 2>&1 |
  grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -n 1
```

From outside the VM, open the new URL with normal certificate validation.
Verify login and an existing demo booking in **My Reservations** before
sharing the refreshed URL. Use the same procedure after a VM restart. The
systemd unit starts the application stack, and the temporary tunnel is started
separately. To stop the tunnel after the demo and retain it for recovery, run
`sudo -n /usr/bin/docker stop allocat-scrum109-quick-tunnel`.

### Tunnel restart verification

On November 20, 2026 at 11:07 PM CST, the operator stopped and started only
`allocat-scrum109-quick-tunnel`. The application systemd unit remained active.
The tunnel reported a new start time, `2026-11-21T05:07:15.231791308Z`. The
operator recovered the new URL from `docker logs --since "$started_at"`,
using the procedure above. From a Mac outside the VM, the new `/login` route
returned HTTP 200 and the anonymous reservations API returned HTTP 401.
Both requests passed certificate validation.

Using the recovered URL, Puspa reported signing in on a phone and seeing an
existing Demo Group Study booking for Monday, November 23, 2026 marked
**Confirmed** in **My Reservations**. The browser and network were unrecorded.

### User-reported phone evidence before the restart

Over Wi-Fi, the user reported opening the tunnel page, signing in, and seeing a
future booking appear in My Reservations. Device and browser details were not
recorded. Mobile-data testing was inconclusive because `example.com` also failed
on that connection. Real-camera scanning remains unverified under SCRUM-110.

## PR #58 review follow-up

On November 20, 2026 (Central time), the direct `/login` probe from the Mac
failed during TLS negotiation before an HTTP response. The existing Quick
Tunnel returned HTTP 200 for `/login` with certificate validation enabled.
From the Mac, the fictional student login and authenticated account and
reservation reads returned HTTP 200. The reservation list contained four
existing bookings. The anonymous reservation read returned HTTP 401. These
checks used the tunnel and performed no booking writes.

The VM reported the tunnel running on `allocat-demo_default` with restart
policy `no`. The recovery procedure above was documented from that running
configuration. See [tunnel restart verification](#tunnel-restart-verification)
for the subsequent restart. The installed systemd unit passed `systemd-analyze verify` and reported active. Both off-VM backup
archives had readable `pg_restore --list` inventories. This check did not
restore either database.

Bitbucket showed zero builds for PR #58 and prompted for its initial
Pipelines setup. Starting the configured branch pipeline for `f0908d65`
returned HTTP 400 and created no run. Bidhan accepted the recorded local
checks for this configuration and documentation PR and deferred Bitbucket
Pipelines setup to separate work. [PR #58 review decision](https://bitbucket.org/cs3398-enceladus-f26/allocat/pull-requests/58#comment-907480978)

Local verification at `f0908d65` returned:

| Check | Result |
| --- | --- |
| Production and demo Compose configuration with dummy values | Passed |
| Caddy config validation in Docker | Passed with a formatting warning |
| Reservation tests with disposable PostgreSQL | 746 passed |
| Frontend lint, TypeScript and production build | Passed |
| Frontend tests | 471 passed, one SVG Blob assertion failed; the same test failed on merge base `5f2e270` |

## Checks performed in the VS Code review

- Compared the three source configuration files with the committed copies.
- Merged the Compose files locally using dummy values. Compose accepted the
  configuration, and the rendered model confirmed the ingress ports, mount,
  volumes, and gateway dependency.
- Validated the Caddyfile in an isolated Docker container with networking
  disabled. Caddy accepted the file with a formatting warning, and adaptation
  confirmed the configured hostname, HTTPS listener, and `gateway:81` route.
- Inspected the systemd directives and Compose options locally.
  `systemd-analyze` was unavailable on macOS, so Linux unit validation remains
  unverified. The review did not contact the VM or retest public HTTPS.
- Compared this guide's runtime variables and Compose invocations with the
  committed configuration. The runbook commands were reviewed locally.

## Local upgrade and rollback rehearsal

On November 20, 2026, the release and rollback checks passed on local Docker
Desktop (Linux ARM64, Compose v5.4.0). The harness extracted `git archive`
outputs for baseline `892bc9b` and candidate `ba18bf0` into temporary directories
outside the checkout. The candidate archive included SCRUM-105 and both rebased
SCRUM-109 commits. The harness supplied the versioned overlay and Caddyfile
separately for the older baseline archive. Both projects used generated test
credentials and bound only to `127.0.0.1`.

| Project | Gateway port | Caddy test port | Purpose |
| --- | --- | --- | --- |
| `allocat-109-f3eqwtm5-seed` | 43129 | 30795 | Seed the baseline and take both backups |
| `allocat-109-f3eqwtm5-copy` | 23028 | 27686 | Restore the pair, upgrade, and roll back |

The following excerpts use `dc` for the harness's `docker --context
desktop-linux compose` invocation with its generated `--env-file`, unique `-p`,
production and demo Compose files, and loopback-only overlay. Redirections go to
and from its temporary backup directory.

```sh
# Build the selected source and start the gated stack.
dc build
dc up -d --wait --wait-timeout 180 gateway

# Quiesce the source project, then start only its database services.
dc stop
dc up -d --wait --wait-timeout 180 db reservation-db
dc exec -T db sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$backup_dir/backend.dump"
dc exec -T reservation-db sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$backup_dir/reservation.dump"
```

The harness ran `pg_restore --list` against both dumps and recorded SHA-256
hashes for the pair. It verified both hashes before each restore.

| Disposable dump | Bytes | SHA-256 |
| --- | ---: | --- |
| `backend.dump` | 36317 | `8508f060335979f668c66d20d728b81f44eb892e183fb3bdbf8ef66892676cf7` |
| `reservation.dump` | 46493 | `e83120b6f209d0f19b43c97fa0aea25dcdd8d337caa1b7eb5dd2c1c606e494b0` |

The restored project used `pg_restore --single-transaction` for each database.
For rollback, the harness stopped the candidate, selected the baseline source,
then ran `dropdb --if-exists --force` and `createdb -T template0` in each
disposable database service before restoring the same pair. Builds and the
gateway-only start above ran from each selected source. The candidate's shared
database checker ran from its source mounted read-only into `backend-migrate`.

```sh
dc run --rm --no-deps -v "$PWD:/repo:ro" -w /repo backend-migrate \
  python ci/check_shared_migration_heads.py
dc run --rm --no-deps backend-migrate python -m alembic -c /app/alembic.ini current
dc run --rm --no-deps backend-migrate python -m alembic -c /app/alembic.ini heads
dc run --rm --no-deps waitlist-migrate python -m alembic current
dc run --rm --no-deps waitlist-migrate python -m alembic heads
dc run --rm --no-deps reservation-migrate python -m alembic current
dc run --rm --no-deps reservation-migrate python -m alembic heads
```

- **Migrations.** All three jobs exited zero and `current` matched `heads`
  after the baseline, restored-source, candidate, and rollback gated starts.
  The heads were `0002_reservations_allocations`, `0002_waitlist_operations`,
  and `0004_offer_leave_marker`. The candidate also passed the SCRUM-105
  shared-database checker. Caddy and the worker were stopped during each
  gated check. These revisions share the same migration heads.
- **Retained records and APIs.** The copied databases matched the original
  snapshot of three fictional users, two resources, one waitlist entry, two
  reservations and two allocations. After the candidate update and after
  rollback, both students could authenticate through nginx. The harness
  matched identities, waitlist state, and retained booking history, and
  confirmed the retained room slot was unavailable. In each phase, a new
  booking returned `201 CONFIRMED` and appeared in history. Both
  `/api/v1/resources` and `/api/v1/resources/availability` returned
  `isAvailable=true` before the new booking and `false` afterward. The
  candidate-only booking was absent immediately after rollback, before the
  separate rollback smoke booking.
- **Worker and ingress.** After the gated checks, `dc up -d --wait
  --wait-timeout 180` started each full stack. The independent worker ran
  `python -m app.worker`, and Caddy returned HTTP 200 for `/login` over
  loopback. On the explicit stop before rollback, Docker reported worker exit
  137 with `OOMKilled=false`. This confirms startup in each phase and leaves
  graceful worker shutdown unverified.
- **Harness and cleanup.** The first pass stopped after baseline migrations
  because the harness passed an unsupported argument to `Path.open`. The
  corrected pass started from clean projects. Cleanup used `dc down --volumes
  --rmi local` for just those two projects. Their containers, networks,
  volumes, and project images were confirmed removed.

The rehearsal used representative fictional data and a local HTTP-only
Caddyfile with automatic HTTPS disabled. It exercised the Compose startup
command used by the unit. Hosted systemd, public DNS and TLS, and phone scanning
remain outside this run. The live deployment remains at `892bc9b`. The historical
hosted deployment evidence above is unchanged.

## Remaining acceptance checks

- [x] Exercise the temporary tunnel restart and recover the new URL.
- [x] Verify phone login and an existing booking through the recovered URL.
- [ ] Verify direct public access from an independent network before relying on
  the direct URL. Verify both maintenance gates before a future cutover.
- [ ] Verify phone access over mobile data on a working connection.
- [ ] Under SCRUM-110, verify real-phone camera permission, capture, and scanning
  of a physical QR code through the check-in flow. The recorded QR payload only
  exercised the application path after a code is supplied.
- [ ] Verify retention against the intended hosted demo records during the
  approved release. The local rehearsal used fictional records. The live
  deployment started with fresh demo data. SCRUM-105's release procedure
  excludes old demo bookings. Any separately required legacy import needs its
  own approval and verification.
