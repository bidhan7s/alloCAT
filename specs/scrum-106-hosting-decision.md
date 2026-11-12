# SCRUM-106 — Hosting decision draft

Date: November 12, 2026. Status: **Oracle A1 is an unverified candidate; no host
selected.** See the [hosting comparison](scrum-106-hosting-comparison.md) and
[requirements](scrum-106-hosting-requirements.md).

Oracle remains unverified until we confirm account access, available free
capacity, and a workable public HTTPS setup. Published allowances do not establish
our account's entitlement or physical VM availability. Render and Koyeb's native
free offerings do not meet the full-stack requirements documented in the comparison.

## Remaining checks

- **Account/console:** confirm eligibility, home region, IAM access, remaining A1
  CPU/RAM and storage allowances, and billing controls. Check the complete proposed
  configuration is free beyond trial credits. A later authorized allocation must
  establish physical capacity; selectable shapes and quotas alone cannot.
- **HTTPS plan:** establish hostname/DNS control, public IP availability/cost,
  routing and ingress permissions, reverse proxy, and certificate renewal.
- **Local packaging:** verify ARM64 builds, migrations, routing, and integration
  tests against real PostgreSQL before attempting a hosted trial.
- **Deployed trial:** prove public HTTPS, full application flows, measured resource
  use, no-show processing without browser traffic, reboot recovery, and external
  worker-progress alerts. Test restoration of both databases from retained backups
  outside the VM's failure boundary; persistent volumes alone are not recovery proof.
- **Uptime decision:** explicitly assess whether the team accepts Oracle's idle
  reclamation risk. Losing the VM stops the worker and can breach no-show timing;
  a passing trial does not remove this documented risk.

## Packaging handoff for Bidhan

Bidhan needs the target architecture (proposed Ubuntu ARM64), agreed hostnames and
API routes, configuration variable names, migration order, storage mounts, and
startup/recovery expectations. Supply secrets separately, outside the repository.
Provider-specific values remain pending the checks above.

The package should include a production frontend build and HTTPS proxy with SPA
fallback; API start commands without development reload; all Backend, Waitlist,
and Reservation migration files/jobs; and an independent supervised worker.
Include coordinated Reservation booking/availability routing, both PostgreSQL
volumes, private database networking, health checks, backup/restore instructions,
and worker-progress monitoring. Verify startup and restart behavior on ARM64.
This is a proposed handoff checklist, not evidence that packaging is complete.

## Browser coverage the team can actually test

| Environment | Confirmed access and scope |
| --- | --- |
| Desktop Chrome on the user's MacBook Air | Confirmed by the user. Record browser/macOS versions and results when testing; access does not mean tests have passed. |
| Chrome mobile emulation on that MacBook Air | Available for responsive layout checks. This is desktop emulation, not a mobile browser or real-phone camera test. |
| Real-phone browsers | Not confirmed. Identify a tester, device, OS, and browser before claiming mobile coverage; verify HTTPS camera permission and QR scanning on the actual phone. |

No Safari, Firefox, Android Chrome, or iPhone Safari access or results are claimed.
Real-phone check-in/camera evidence remains an open verification item.

This note authorizes no provisioning, account creation, payment entry, or deployment.
