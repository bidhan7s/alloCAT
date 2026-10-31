# SCRUM-84 — Waitlist validation and queue regression tests

[Jira task](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-84).
Contracts: [storage](scrum-81-waitlist-storage.md),
[API](scrum-82-waitlist-endpoints.md), and
[booking rules](reservation-rules.md).

These regressions extend the existing storage, endpoint, and integration tests.
They reuse the real Waitlist application and disposable PostgreSQL fixtures;
account, resource, policy, and availability HTTP responses are simulated.

| Requirement | Added evidence |
| --- | --- |
| Concurrent duplicate joins | Two API requests finish validation and race independent database sessions; exactly one receives 201 and one receives 409. Includes equivalent timezone offsets. |
| Exact-interval queues | Concurrent overlapping requests with different ends both join their own queues. API listing also separates changes to start, end, and resource. |
| Deterministic order and positions | Public positions include other owners, use join time then ID, include OFFERED, exclude terminal history, and update after earlier owners leave. |
| Ownership and history | Other-owner leave cannot modify any stored field; personal lists expose only owned entries. Concurrent and repeated leaves retain CANCELLED records and original join timestamps. |
| Invalid resources and times | Rejected joins leave a pre-existing history row unchanged, including its timestamps. Covers missing/inactive resources, malformed fields, past/reversed intervals, duration/advance limits, and available slots. |
| Current booking policy | A controlled API clock checks inclusive limits and one-microsecond violations using a 90-minute maximum and 3-day advance window; policy changes are fetched again. No extra slot-alignment rule is added. |
| Dependency failures | Each required API is tested with 503, timeout, connection failure, redirect, invalid JSON, and incomplete data. Each produces a retryable 503 without inserting or editing entries. Actual 401 responses remain authentication failures. |
| No reservation or hold | Successful room/equipment joins insert only Waitlist interest, preserve unrelated storage/history, and make only the four expected validation calls. |

The no-hold test checks Waitlist storage and outbound request boundaries. It does
not inspect a live Reservation database or establish live service connectivity;
those require a separate multi-service check. Likewise, simulated account checks
do not exercise backend JWT cryptography.

From `waitlist/`, with pinned requirements installed and
`MIGRATION_TEST_DATABASE_URL` pointing to an appropriate PostgreSQL test database:

```powershell
python -m pytest -q
python -m ruff check .
```

The fixtures create and remove only UUID-named test schemas. PostgreSQL cases
skip without the test URL; skipped tests do not verify ranking, transactions, or
concurrency. No Waitlist schema, migration, or booking policy changes are part
of this task.

## Verification — October 30, 2026

After terminal execution was authorized, the checks ran with Python 3.12,
PostgreSQL 16 in UTC, and the repository's installed frontend tooling.
PostgreSQL suites used disposable schemas, including actual migrations.

| Check | Result |
| --- | --- |
| Waitlist Pytest, including 61 new SCRUM-84 cases | 211 passed; no skips |
| Backend Pytest | 519 passed; no skips |
| Reservation-service Pytest (`tests/`) | 239 passed; no skips |
| Frontend Vitest | 189 passed |
| Ruff for all three Python services | Passed |
| Frontend ESLint, TypeScript, production build | Passed |
| Live Vite/backend/Reservation/Waitlist HTTP workflows | Passed |
| Isolated Docker Compose integration suite | 15 passed; no skips |

The live check used synthetic accounts and disposable schemas. It exercised
booking, joins, duplicate rejection, owner privacy, positions after leaving,
repeated cancellation, rejoining, account role/status checks, and rejection of
available slots. It inspected actual Reservation storage to confirm that joins
created no additional allocation. Actual dependency shutdowns verified safe
failures, no inserted entries, and recovery after Waitlist restart.

The broader run exposed a Reservation booking race: simultaneous GiST exclusion
checks can abort a transaction with PostgreSQL deadlock SQLSTATE `40P01` instead
of an exclusion violation. Booking now rolls back and retries that transaction
once with fresh rows and a fresh conflict check. Other operational failures
are not retried. PostgreSQL regressions verify recovery, the retry bound,
rollback without orphan rows, and the original one-winner booking race.

Verification also fixed test-only Windows subprocess setup (`SYSTEMROOT`) and
two assigned-lambda lint errors. Frontend Docker context excludes generated
dependencies, npm cache, build outputs, and local environment files.

The Docker check built current source in the separate
`allocat-scrum84-review` project, used temporary database storage with no host
ports or application volumes, and exercised real backend/Reservation/proxy
traffic, worker release, authentication, catalog availability, and cancellation.
Its integration suite does not include Waitlist; the separate live HTTP check
above covers Waitlist against actual dependencies. Temporary review services
and schemas were cleaned up after verification; the normal application stack
was not started.

Non-failing diagnostics included a Starlette/AnyIO deprecation warning, a backend
Pytest cache-write warning, and a Vite dependency-scan shutdown message during
passing proxy tests. No browser walkthrough or Bitbucket CI run is claimed.
