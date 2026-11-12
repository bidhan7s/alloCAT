# SCRUM-106 — Free hosting comparison

Reviewed: November 12, 2026. Scope: Render and Koyeb's published free offerings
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

**Neither candidate satisfies the full requirements at no cost.** This is a
documentation-based eligibility result, not a measured deployment result.
Public HTTPS alone does not establish suitability for the complete application.

## Capability comparison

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

Do not select either native free offering for the full-app deployment under the
committed requirements. They may support limited previews, but a successful preview
would not establish full-stack compliance. An external database alone would not
resolve the worker/compute blockers. Any future alternative should be checked
against the same baseline before creating accounts or deploying; no alternative
architecture or provider has been approved by this note.

## Official sources

All sources below were accessed November 12, 2026. Plan terms can change; recheck
before provisioning. Provider facts are cited by source key at the relevant table
row; arithmetic and suitability conclusions are our analysis.

- [R1 — Render: Deploy for Free](https://render.com/docs/free)
- [K1 — Koyeb: Instances, Free Instances](https://www.koyeb.com/docs/reference/instances)
- [K2 — Koyeb: Databases, instance types and limits](https://www.koyeb.com/docs/databases)
- [K3 — Koyeb: Pricing FAQ, free tier and card/signup billing](https://www.koyeb.com/docs/faqs/pricing)
- [K4 — Koyeb: Edge Network, TLS](https://www.koyeb.com/docs/reference/edge-network)
