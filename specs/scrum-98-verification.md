# SCRUM-98 verification

Verified November 9, 2026 on the user-confirmed
`SCRUM-98-Authenticate-the-minimal-background-service` branch. No Git commands,
branch operations, commits, pushes, rebases, or squashes were performed.
The pre-existing untracked `backend/alembic.ini` was not changed.

## Delivered behavior

* Backend exposes service-authenticated, read-only current account and resource
  snapshots, without profile details or password hashes.
* Distinct Backend and Waitlist credentials use `Authorization: Service ...`.
  User JWTs cannot authorize internal reads; internal credentials cannot act as
  users. Waitlist has the dependency that SCRUM-86's internal router will attach.
* Reservation's adapters use injected HTTP clients, bounded timeouts, strict
  response correlation, and explicit retryable dependency failures. They do not
  automatically retry mutations, write another service's data, or treat failures
  as an empty queue. Queue acknowledgment verifies operation, entry, and offer.
* Environment examples and Compose wire credentials only to the relevant server
  processes. No credentials or configuration were added to frontend code.
* The [integration contract](scrum-98-internal-service-contract.md) defines the
  receiving interface for SCRUM-86. Queue endpoint implementations, durable
  deduplication/recovery, offers, and account caps remain their own tasks.

## Recorded results

Python 3.12.14, repository-pinned dependencies, and a temporary PostgreSQL 16.15
instance bound to loopback. Backend, Waitlist, and Reservation used separate
disposable databases; their tests created isolated schemas. No user/shared
database was reset or changed. PostgreSQL sessions used UTC.

| Check | Final result |
| --- | --- |
| Backend full suite | 573 passed, 0 failed, 0 skipped |
| Waitlist full suite | 227 passed, 0 failed, 0 skipped |
| Reservation full suite | 296 passed, 0 failed, 0 skipped |
| Total | **1,096 passed, 0 failed, 0 skipped** |
| Ruff: Backend, Waitlist, changed Reservation Python files | Passed |
| Native startup with malformed credentials, all receiver/caller settings | Rejected; errors did not expose the supplied secret |
| Compose YAML parsing and credential routing assertions | Passed |

The suites include real Reservation-client → Backend-HTTP → PostgreSQL checks
for current account/resource state and rejected service credentials. Authentication
tests cover real human JWT rejection, wrong receiver credentials, duplicate
headers, missing configuration, public-route separation, and sensitive response
fields. Client tests cover timeouts, redirects, malformed replies, mismatched
records/operations/intervals, explicit empty queues, and acknowledgment conflicts.

The first portable database inherited America/Chicago. Three existing timestamp
string assertions failed under that setting; configuring only the disposable
databases to UTC resolved them. The final Backend and Reservation full-suite
reruns passed without changing those tests or application timestamp handling.
The test suites report a Starlette/AnyIO deprecation warning.

Docker was unavailable in this execution environment: images and Compose startup
were not run here. Native HTTP startup and configuration were exercised instead.
Queue receiver integration cannot be run until SCRUM-86 implements its endpoints;
the tests do not claim that the full offer/reallocation flow exists.

## Pre-commit scope review

Compared the changed source with SCRUM-98 and the neighboring Jira task
descriptions. Service credentials, the Waitlist authentication dependency,
read-only Backend snapshots, HTTP adapters/request contracts, and credential
startup wiring implement SCRUM-98. The adapters only request selection and
acknowledgment over HTTP; they do not select candidates or change queue state.

No queue/offer business logic from SCRUM-86–90, frontend/notification work from
SCRUM-93–97, cap/completion logic from SCRUM-99/100, or migration/gateway/release
work from SCRUM-102–105 was implemented. Authentication-specific integration
tests satisfy SCRUM-98's own verification requirement; the broader cap and
completion scenarios of SCRUM-101 remain separate.

Removed an unnecessary client-side limit of 1000 excluded queue entries: no
confirmed requirement specified that limit. The client now validates IDs and
intervals without adding a candidate-count policy. After this adjustment,
the Reservation internal-client suite passed **50 tests**, and Ruff passed for
the same scope listed above. A subsequent full pre-commit recheck passed all three
service suites after the scope adjustment and timestamp fix below. No Git
operations were performed.

The final review reproduced a timestamp comparison error across Chicago's
repeated daylight-saving hour: a valid 30-minute interval could appear reversed
in local wall time. The HTTP client now normalizes request and response times to
UTC before validating/correlating intervals. Two regression cases verify both a
valid repeated-hour interval and reversed actual instants with ordered local wall
times. All **52 internal-client tests** and the full **296-test Reservation suite**
passed after the correction. Backend and Waitlist also passed their full suites
in the same pre-commit recheck; the result table above reflects these final runs.

## Reproducing checks

Install the pinned requirements into a Python 3.12 environment. Configure
`MIGRATION_TEST_DATABASE_URL` to an isolated PostgreSQL test database whose session
timezone is UTC. The existing tests require schema/extension creation rights.
For Reservation, also set `CI_POSTGRES_URL` to its test URL and `DATABASE_URL` to a
valid PostgreSQL URL. Supply the usual Backend `JWT_SECRET` for Backend startup.
Do not use internal service credentials as the JWT signing secret.

| Working directory | Command |
| --- | --- |
| Repository root | `python -m pytest -c backend/pyproject.toml backend/tests -q` |
| `waitlist/` | `python -m pytest -q` |
| `reservation-service/` | `python -m pytest tests -q` |
| Repository root | `python -m ruff check backend waitlist reservation-service/app/core/config.py reservation-service/app/internal_clients.py reservation-service/tests/test_internal_clients.py reservation-service/tests/test_internal_http_integration.py` |

To exercise the internal reads locally, generate independent secrets as described
in the contract, configure matching caller/receiver values, and start the usual
Backend and Reservation processes. Public authenticated workflows keep using
their existing bearer JWTs. A blank internal credential intentionally disables
internal calls with a retryable 503; it does not authenticate an anonymous caller.
