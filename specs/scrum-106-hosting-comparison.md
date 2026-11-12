# SCRUM-106 — Free hosting comparison

Reviewed: November 12, 2026. Scope: Render, Koyeb, and Oracle A1's published free offerings
for the entire app, without promotional credits, paid upgrades, or multiple accounts.
Only official provider documentation is used below. No accounts were created or
inspected and no deployment was performed.

## Baseline and result

The baseline is the committed [full-app hosting requirements](scrum-106-hosting-requirements.md).

We need three FastAPI APIs, a production frontend, an independent continuous
Reservation worker, two durable logical PostgreSQL databases, migration execution,
and public HTTPS. Two logical databases may share a server if permissions permit.
The worker polls every 30 seconds; idle suspension conflicts with releasing
no-shows within the agreed 60-second tolerance after the check-in deadline.

**Render and Koyeb do not satisfy the full requirements at no cost. Oracle A1
remains a candidate, with account eligibility, capacity, and operation unverified.**
These are documentation-based assessments, not measured deployment results.
Public HTTPS alone does not establish suitability for the complete application.

## Render and Koyeb capability comparison

| Requirement | Render free offering | Koyeb free offering |
| --- | --- | --- |
| APIs | Python web services supported; free static sites available. [R1] | One free web instance per organization: 512 MB RAM, 0.1 vCPU, 2 GB SSD, Frankfurt or Washington, D.C. This does not provide three separately hosted free APIs. [K1] |
| Continuous worker | No free background-worker service type. [R1] | Free instances explicitly cannot be Worker Services. [K1] |
| Two persistent PostgreSQL databases | One free Postgres instance per workspace, 1 GB, expires after 30 days; deleted after a further 14-day upgrade grace period. No managed backups. Even if multiple logical databases were possible, expiration fails durability. [R1] | One free database service, 1 GB data, only five active compute hours/month. Continuous database access is not covered; two independently provisioned free database services are unavailable. Logical-database permissions remain unverified. [K2, K3] |
| Public HTTPS | Managed TLS supported on free web services. [R1] | Generated `koyeb.app` public endpoint uses automatic TLS/HTTPS. [K4] |
| Idle behavior | Web services sleep after 15 minutes without inbound traffic; waking takes about a minute. [R1] | Free instance scales to zero after one hour without traffic; custom scaling is unavailable. [K1] |
| Continuous-use quota | 750 web instance-hours/month shared per workspace; exhaustion suspends services. [R1] | Database compute allowance above is far below a continuous month. [K2] |
| Local database storage alternative | Free web services have no persistent disks. [R1] | Free instances cannot attach volumes. [K1] |

The three Render APIs alone would use 2,160 instance-hours in a 30-day month if
kept running continuously (3 × 24 × 30), exceeding the documented shared allowance.
This arithmetic is our inference. Co-locating processes is not a verified solution:
it would require new packaging, resource measurements, and process supervision,
and would not resolve the documented sleep or database limits.

## Billing, cards, and other quotas

| Candidate | Published behavior | Account-level verification still needed |
| --- | --- | --- |
| Render | Docs describe operation without a payment method; bandwidth overage then suspends free services and exhausted build minutes block builds. With payment details, overages can be billed. Free services lack shell access/one-off jobs and cannot receive private-network traffic. [R1] | Confirm signup verification/card prompts, available free plans, remaining bandwidth/build allowances, billing controls, database connection limits, and an executable migration path. No universal no-card signup guarantee is established here. |
| Koyeb | Credit card required; $29 authorization hold. FAQ says signup selects Pro and charges a prorated amount; downgrading to Starter is possible. Do not assume zero-cost onboarding. Usage beyond allowances can incur charges. [K3] | Confirm whether signup offers a genuinely zero-charge Starter path before entering payment details; check validation, plan, free slots, bandwidth/build allowances, database connection limits, and migration execution options. |

These checks require the intended account's console or provider confirmation;
they have not been performed. No paid plan, card entry, or account action is
authorized by this comparison. Unknown numeric quotas are deliberately left
unverified rather than inferred from older pricing articles.

## Oracle A1 — candidate pending verification

### Published capabilities and limits

Oracle documents a home-region A1 allowance of 1,500 OCPU-hours and 9,000 GB-hours
per month, equivalent to 2 OCPUs and 12 GB RAM for Always Free tenancies. It also
includes 200 GB of combined boot/block storage and five volume backups. Hardware
capacity may be unavailable despite a free allowance. [O1]

Oracle may reclaim idle compute after a seven-day period meeting its utilization
criteria: CPU at the 95th percentile below 20%, network below 20%, and memory below
20% for A1. This is an uptime risk, not a guarantee of continuous availability. [O1]

Card verification and temporary authorization holds apply. Always Free differs
from trial credits; paid accounts can incur charges above free allowances. Free
Tier has no SLA. [O2] Public IP assignment is supported [O3], and Oracle publishes
10 TB/month of free internet egress [O4]. Neither fact alone establishes a zero-cost
public HTTPS deployment.

Docker supports Ubuntu ARM64 and the Compose plugin. [D1] Our proposed layout is
one eligible Ubuntu A1 VM running the frontend, three APIs, independent worker,
and both PostgreSQL containers. This is our architecture proposal, not a provider
guarantee that our images build or the full stack fits. Both databases would be
self-managed PostgreSQL, rather than Oracle's managed Autonomous Database.

Public HTTPS would require a reverse proxy, permitted ingress, a reachable address,
and certificate provisioning/renewal. An existing hostname we control with a free
Let's Encrypt certificate is one possible approach. [L1] Hostname access and any
domain cost remain unverified; OCI VM provisioning does not configure app HTTPS.

### Account and console checks not performed

| Area | What to inspect before provisioning |
| --- | --- |
| Access | Existing account eligibility/status, home region, compartment, and IAM permission to manage compute, volumes, and networking. |
| Capacity | Remaining A1 CPU/RAM limits, current consumption, eligible Ubuntu image, and selectable shape/availability domains. Quota and shape selection do not prove physical allocation capacity; a later authorized launch is needed to establish that. |
| Billing | Always Free eligibility of every selected resource, account/trial status, estimates, current charges, quotas, and billing alerts. Do not rely on trial credits or upgrade to resolve a capacity error without a separate decision. |
| Persistent storage | Remaining combined storage and backup allowance, eligible region/performance settings, volume mounts, and retention/deletion settings. Confirm the provider's exact reclamation and volume-recovery behavior rather than assuming all disks survive. |
| Public access | Public IP availability and pricing, public subnet, internet gateway/routes, security rules, and permission for HTTPS ingress. Keep PostgreSQL private. |
| HTTPS ownership | Existing hostname/DNS control and certificate validation/renewal plan; verify any associated charges. |

No console access, payment entry, account creation, or resource allocation has
been performed. Published entitlement is not evidence that our account can obtain
the proposed VM at no cost.

### Evidence requiring a deployed trial

- Build and run every image on ARM64; measure memory, CPU, disk, connection usage,
  and worker lag with representative traffic and overdue work.
- Verify public HTTPS, frontend/API routing, certificate renewal, migrations,
  authenticated service calls, and database writes on the actual network.
- Observe operation without browser traffic, including worker successful-pass
  timestamps and overdue backlog. An idle trial cannot eliminate Oracle's future
  reclamation right, and artificial traffic is not a substitute for reliability.
- Exercise VM reboot and service recovery; confirm both databases retain bookings
  and the worker catches eligible overdue reservations after restart.
- Restore backups of both databases into isolated storage and verify migrations,
  accounts, bookings, allocations, and application consistency. Measure restoration
  time and the potential loss of changes since the backup.

If the single VM is reclaimed or unavailable, all APIs, both database processes,
and the worker stop. No-show release pauses and can miss the 60-second target.
Restarting the worker against recovered storage should allow eligible overdue
work to catch up, but cannot undo the outage or recover missing data.

Persistent volumes preserve data independently of container lifetimes; they are
not backups. They do not protect against deletion, corruption, mistaken volume
removal, or loss of access. Retention during reclamation is unverified. Volume
snapshots alone also do not establish a consistent PostgreSQL recovery procedure.
We need retained backups with a tested restore path for both databases; otherwise
saved bookings cannot be claimed recoverable. Monitoring should run outside the
VM so a host outage does not also silence detection.

## Local checks versus deployed evidence

Before any trial, local verification can establish production image/build
correctness, frontend proxy replacement and SPA fallback, synchronized booking
and availability routing, all three migration histories, PostgreSQL `btree_gist`
and exclusion constraints, and the full authenticated application flow.
Use isolated PostgreSQL storage to test no-show timing, timely check-in races,
worker catch-up after restart, database outage recovery, and retained volumes.
Record real PostgreSQL integration results and skipped tests; unit-only success
does not establish database compatibility. These checks have not been run here.

Account access must establish database creation privileges, extension support,
secrets/network configuration, exact quotas, billing controls, and remaining free
allocations. A deployment trial would then need to demonstrate real HTTPS routes,
idle-period behavior without browser traffic, measured no-show delay, restart
recovery, hosted data survival, and backup restoration. A short trial cannot prove
indefinite availability or override a documented eligibility blocker.

API `/health/live` proves only that an API answers. `/health/ready` checks its
database query, not worker progress or migration completeness. Worker process
status is also insufficient: the current loop can remain running while passes fail.
A meaningful trial needs successful-pass timestamps and overdue-backlog age,
plus error/restart alerts; that monitoring is proposed work, not an existing feature.

## Decision for the next step

Do not select Render or Koyeb's native free offering for the full-app deployment under the
committed requirements. They may support limited previews, but a successful preview
would not establish full-stack compliance. An external database alone would not
resolve their worker/compute blockers. Keep Oracle A1 as a candidate for account
and capacity verification followed by an authorized trial. Its documented idle
reclamation remains an uptime risk even if a trial passes. No provider or deployment
architecture has been approved by this note.

## Official sources

All sources below were accessed November 12, 2026. Plan terms can change; recheck
before provisioning. Provider facts are cited by source key at the relevant table
row; arithmetic and suitability conclusions are our analysis.

- [R1 — Render: Deploy for Free](https://render.com/docs/free)
- [K1 — Koyeb: Instances, Free Instances](https://www.koyeb.com/docs/reference/instances)
- [K2 — Koyeb: Databases, instance types and limits](https://www.koyeb.com/docs/databases)
- [K3 — Koyeb: Pricing FAQ, free tier and card/signup billing](https://www.koyeb.com/docs/faqs/pricing)
- [K4 — Koyeb: Edge Network, TLS](https://www.koyeb.com/docs/reference/edge-network)
- [O1 — Oracle: Always Free resources, compute, reclamation, and storage](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- [O2 — Oracle: Free Tier FAQ, eligibility, cards, billing, and SLA](https://www.oracle.com/cloud/free/faq/)
- [O3 — Oracle: Public IP addresses](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/managingpublicIPs.htm)
- [O4 — Oracle: Virtual Cloud Network pricing](https://www.oracle.com/cloud/networking/virtual-cloud-network/pricing/)
- [D1 — Docker: Install Engine on Ubuntu, ARM64 and Compose support](https://docs.docker.com/engine/install/ubuntu/)
- [L1 — Let's Encrypt: Free certificate FAQ](https://letsencrypt.org/docs/faq/)
