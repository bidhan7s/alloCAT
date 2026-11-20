# SCRUM-101 — Reservation rules and service failure verification

[SCRUM-101](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-101)
verifies the [SCRUM-91 story](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-91).
Its policy comes from the implemented [SCRUM-98 service contract](scrum-98-internal-service-contract.md),
[SCRUM-99 account limit](scrum-99-account-reservation-limit.md),
[SCRUM-88 claim coordination](scrum-88-claim-leave-coordination.md), and
[SCRUM-100 completion contract](scrum-100-scheduled-completion-and-waitlist-claims.md).
The [room check-in contract](scrum-67-room-check-in-api.md) resolves the PRD's
earlier boundary question: first check-in is strictly before the deadline;
no-show release is eligible at the deadline.

The post-rebase results at the end of this document supersede the initial
run's skipped SCRUM-89 module and unverified CI orchestration.

## Added coverage

`reservation-service/tests/test_reservation_rules_live.py` uses the existing
`live_flow` fixture to migrate separate temporary PostgreSQL databases, start
actual Backend/Waitlist/Reservation APIs, register fictional users, and obtain
real bearer tokens. Race tests start a second Reservation process sharing the
same Reservation database. HTTP calls and application dependencies are real;
no endpoint overrides, HTTP mocks, or process-local booking locks are used.

| Scenario | Required result and inspected evidence |
| --- | --- |
| Direct booking races an offer claim for the last account place | For students and administrators, and room/equipment direct bookings, exactly one succeeds. The loser gets `RESERVATION_LIMIT_REACHED`. Two counted reservations remain, with matching allocations and no overlapping live claims. A rejected claim retains its original pending offer hold. |
| Two processes claim the same offer at the cap | Both return the same reservation. A later replay changes no stored history. Exactly one reservation references the offer. |
| Resource changes after the offer becomes ready | `DISABLED`, `MAINTENANCE`, and `RETIRED` each reject the claim without changing the offer, allocation, or processing history. |
| Ownership, suspension and overlap | Another owner cannot claim the offer; a direct booking cannot take its held interval; suspension blocks an existing bearer token. Rejections leave Reservation storage unchanged. |
| Internal caller permissions | Each receiver rejects absent, human administrator, incorrect, and other receivers' credentials with a Service challenge and no-store response. Service credentials cannot authorize a public claim. A valid Backend internal read returns only the documented account fields. |
| Backend connection failure | Actual public booking and claim requests return retryable `503` with `Retry-After`, retain session semantics, and perform no Reservation writes. A bound, non-listening loopback socket prevents accidental contact with an unrelated service. |
| Background credential rejection | A real Backend `401` leaves the selected attempt and processing hold retryable, creates no offer, and never becomes an empty queue or ineligibility result. Recovery reuses the same operation identifier. |
| Waitlist unavailable after local claim | Public claim succeeds and its allocation remains attached to the reservation. Failed delivery remains `REQUIRED`; restarting Waitlist and a delivery process reaches `DONE`/`CLAIMED` without another public claim. |
| Scheduled completion | A real HTTP room check-in and scheduled equipment booking do not complete before their end. At their end, a new worker process completes both atomically, preserving check-in, intervals and existing release history. Restart/repeat changes no timestamps and a check-in replay reports the original successful timestamp with current `COMPLETED` status. |
| Check-in and release boundary | A late first scan fails before worker processing. A no-show pass does nothing one microsecond before the stored deadline, releases exactly once at the deadline, and preserves its single release workflow on repetition. A timely saved HTTP check-in prevents release. Foreign-owner and wrong-room scans change nothing. |

Lifecycle worker checks supply explicit `as_of` timestamps to the existing worker
functions in fresh subprocesses. This deterministically tests exact scheduling
boundaries without waiting for wall-clock intervals. Public check-in requests
use the actual server clock. SQL is used only to prepare fixtures and inspect
their owning databases, never as a product-side substitute for service APIs.

Existing suites remain part of verification: `test_account_limit.py` covers
counting statuses/time, rollback, advisory-lock refresh and unsafe transaction
modes; `test_offer_claims.py` covers expiry and rollback; `test_completion.py`
covers competing lifecycle transactions; migration tests exercise constraints
and upgrade/downgrade behavior. Internal-client tests exercise malformed JSON,
redirects, mismatched bindings and transport failures with controlled responses.
Those adapter tests complement the live-service checks; they are not described
as real peer responses.

## Running the checks

Install the pinned Backend, Reservation test, and Waitlist dependencies. Set
`MIGRATION_TEST_DATABASE_URL` to a **disposable PostgreSQL server** whose test
account can create schemas and databases. Set `DATABASE_URL` for Reservation,
`WAITLIST_DATABASE_URL` for Waitlist, and valid distinct test-only service
credentials where required. Backend tests also need a test-only `JWT_SECRET`.
Use UTC PostgreSQL sessions, consistent with the existing Compose test server.

| Working directory | Command |
| --- | --- |
| `reservation-service/` | `python -m pytest tests -q -rs` |
| `backend/` | `python -m pytest tests -q` |
| `waitlist/` | `python -m pytest tests -q` |
| Repository root | `python -m ruff check backend waitlist reservation-service/app reservation-service/tests reservation-service/ci/verify.py` |

The existing Reservation test image and CI verifier collect the new module
automatically. The CI verifier's service-suite allowance is now bounded at
20 minutes to accommodate real peer/replica startup and restart tests, including
native Windows runs. Per-process startup and request timeouts stay bounded.
The isolated Compose command remains:

```powershell
docker compose -p allocat-reservation-tests -f reservation-service/compose.test.yml up --build --abort-on-container-exit --exit-code-from tests
```

Without `MIGRATION_TEST_DATABASE_URL`, PostgreSQL/live tests skip. Skips are not
proof of correctness. No development database, retained offer, claims-enable
flag, routing setting or private environment file needs to be changed.

## Scope and limits

This task adds verification rather than a new reservation policy or schema.
The two-reservation cap is the implemented global SCRUM-99 rule for both booking
roles; pending offers do not consume that cap. Resource states remain the actual
uppercase `ACTIVE`, `DISABLED`, `MAINTENANCE`, and `RETIRED` vocabulary.

The existing `test_live_offer_closure.py` explicitly skips when SCRUM-89's
Reservation closure caller is absent. These tests do not implement offer
decline/expiry cleanup, enable production claims, exercise browser UI, or certify
hosted deployment. Normal claim rollout still requires the retained-offer
reconciliation described in SCRUM-88.

## Initial local verification — November 20, 2026

| Check | Initial result |
| --- | --- |
| New SCRUM-101 live suite | **17 passed**, no skips; 499.30 seconds. |
| Existing Reservation regression suite | **598 passed, 1 skipped**; 504.96 seconds. |
| Backend full suite | **581 passed**, no skips; 291.76 seconds. |
| Waitlist full suite | **524 passed**, no skips; 118.96 seconds. |
| Ruff across Backend, Waitlist, Reservation application/tests and CI verifier | Passed. |

That is **1,720 distinct passing tests**. Reservation coverage was run in two
groups: `tests --ignore=tests/test_reservation_rules_live.py` and the new module
separately. Its single skipped module is the explicit SCRUM-89 closure-caller
dependency noted above, not a missing database configuration. No PostgreSQL
test was skipped for lack of a database. The three existing regression suites
each reported one existing Starlette/AnyIO deprecation warning.

Verification used Python 3.12, a fresh disposable PostgreSQL cluster bound to
loopback with UTC sessions, temporary schemas/databases and service ports, and
test-only credentials. Native runs selected separate `--basetemp` directories
under ignored `.runtime/` and disabled pytest's cache provider because existing
cache directories were inaccessible. The test cluster was stopped afterward.

No application or schema defect required a production-code fix. Hosted CI,
the full CI orchestration command, and browser/frontend checks were not run;
the CI verifier's timeout adjustment was checked by Ruff and inspection. The
default application configuration, private environment files and development
database were not changed.

## Post-rebase verification — November 20, 2026

The task branch has been rebased onto `origin/dev`. SCRUM-89's Reservation
closure caller is now present alongside SCRUM-100's Waitlist receivers, so the
earlier import/feature skip is not an acceptable final integration result.
The full CI verifier and Backend/Waitlist regressions passed against isolated
PostgreSQL storage:

| Check | Post-rebase result |
| --- | --- |
| Full Reservation suite through the CI verifier | **725 passed**, zero skips; 905.50 seconds. Includes all 17 SCRUM-101 live cases and all 8 SCRUM-89 live closure/retained-state/claim-protection cases. |
| Backend full suite | **581 passed**, zero skips; 158.99 seconds. |
| Waitlist full suite | **524 passed**, zero skips; 80.22 seconds. |
| CI authenticated HTTP smoke checks | **9 passed**, zero skips; 121.809 seconds. Uses Backend, two Reservation processes, Waitlist and the worker. |
| Complete `python reservation-service/ci/verify.py` orchestration | Passed with exit code **0**, including unit/integration tests, fresh migrations, fictional seed data, peer startup, worker-driven queue release, smoke checks and application-process cleanup. |
| Ruff across Backend, Waitlist, Reservation application/tests and CI verifier | Passed. |

The current result is **1,839 passing tests with zero skips**. The 17 SCRUM-101
and 8 SCRUM-89 cases are included in the 725 Reservation tests, not counted
again. Each of the three Pytest suites reported the existing Starlette/AnyIO
deprecation warning; there were no test failures.

The CI verifier ran locally using the existing Python 3.12 environment and a
dedicated `reservation_ci` database on the disposable loopback PostgreSQL server
with UTC sessions. It created fresh `backend_integration` and
`reservations_integration` databases, migrated them and started actual service
processes. Native Pytest used an isolated `.runtime/` base directory and disabled
the inaccessible cache provider through `PYTEST_ADDOPTS`. The verifier completed
within the existing 20-minute service-suite allowance. Its application processes
and the disposable PostgreSQL server were stopped after verification.

No application, test or migration fix was required after this rebase. Only this
verification record was updated. Private configuration, development databases and normal
application routing were not changed. Hosted Bitbucket Pipelines and browser
checks were not run locally; publication and PR review remain separate steps.

The HTTP race tests synchronize request starts with a barrier, which does not
by itself guarantee overlapping database critical sections. The existing
account-limit regressions explicitly observe an ungranted advisory lock in
`pg_locks` before releasing the holding transaction. Check-in/no-show regressions
similarly observe a blocked database session. Together these tests provide
controlled lock-contention checks and real-service request coverage.
