# SCRUM-109 — Google Cloud demo deployment

Public demo URL is [https://allocat.35.225.223.14.sslip.io](https://allocat.35.225.223.14.sslip.io).

The November 20, 2026 deployment record identifies `892bc9b` as the application
revision deployed from a tracked Git archive. Commit `8bef812` versions the
previously deployed HTTPS and startup configuration. The recorded application
deployment predates that commit, and there is no record here of a release from
`8bef812`.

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

The November 12 SCRUM-106 decision records that Oracle A1 creation failed for
capacity in Phoenix AD-1, AD-2, and AD-3. A trial-funded Google Cloud VM was
approved for the demo instead.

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
   uses the current hostname. For an archive predating `8bef812`, supply the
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

1. Review the approved revision and migrations. Create a tracked source archive
   with `git archive --format=tar --output=allocat-demo.tar <approved-revision>`
   and extract it into a separate release directory. Record the revision and
   archive checksum. Review runtime image tags or digests for reproducibility.
2. Take and verify the paired database backups below. Leave the systemd unit
   stopped while updating. Put the approved application files in the fixed working
   directory, preserving the private environment, the current hostname in the
   Caddyfile, and the existing Compose project and volumes. If the reviewed unit
   changes, install the updated unit and reload systemd as in initial setup.
3. From the fixed working directory, run `demo_compose config --quiet` and
   `demo_compose build`. Run `sudo systemctl start allocat-demo` to bring up the
   release, then check service status, Compose status, and the public HTTPS
   smoke checks. Record the actual deployed revision and results. For rollback,
   use a schema-compatible revision or a verified backup and restore plan.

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
window, stop the service to quiesce application writes, including the worker.
Start only the two databases, then write a custom-format dump of each to a
protected directory. Run the commands in order and stop if any fails.

```sh
umask 077
backup_dir=$(mktemp -d "$HOME/allocat-backup.XXXXXXXX") &&
  sudo systemctl stop allocat-demo &&
  demo_compose up -d --wait --wait-timeout 120 db reservation-db &&
  demo_compose exec -T db sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    > "$backup_dir/backend.dump" &&
  demo_compose exec -T reservation-db sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    > "$backup_dir/reservation.dump"
```

Verify both dumps using the restore check below. Transfer them using `scp` over
authorized SSH and keep the pair, revision, and date in protected off-host
storage. Retain the matching private configuration separately. If this is a
backup-only window, run `sudo systemctl start allocat-demo` to resume service.

For a restore check, point `backup_dir` at the paired dumps and use a fresh
disposable project name. Start only the database services so the target
databases are empty before the restore.

```sh
restore_project="allocat-demo-restore-$(date -u +%Y%m%d%H%M%S)"
restore_compose() {
  sudo /usr/bin/docker compose --env-file production.env -p "$restore_project" \
    -f compose.production.yml -f compose.demo.yml "$@"
}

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

## Remaining acceptance checks

- [ ] Open the demo URL from another device and confirm access.
- [ ] Verify real-phone camera permission, capture, and scanning of a physical
  QR code through the check-in flow. The recorded QR payload only exercised the
  application path after a code is supplied.
- [ ] Reconcile the deployed demo and its evidence with SCRUM-105.
- [ ] Resolve the retained-data requirement. This deployment started with fresh
  demo data. Reboot persistence and restoring these demo backups do not verify
  a legacy data import or a retained-data cutover.
