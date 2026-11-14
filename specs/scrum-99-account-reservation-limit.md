# SCRUM-99 — Shared account reservation limit

## Policy and API

The Reservation service permits at most **two** reservations per account whose
status is exactly `CONFIRMED` or `ACTIVE` and whose `end_time` is strictly later
than current UTC server time. Count across all resources, categories, and booking
dates together. The requested interval need not overlap an existing reservation
for it to count. Both booking roles, `student` and `administrator`, use this rule.

Terminal records, already-ended reservations, and the reserved
`AWAITING_CHECKIN` status do not count. Pending offers and waiting queue entries
are not reservations and do not consume this account limit. Existing records
are never deleted or changed to bring an over-limit imported account under two;
the account cannot add a reservation until its count falls below two.

Authenticated `GET /api/v1/reservations/booking-rules` adds
`"maximumAccountReservations": 2` alongside its existing duration and advance
fields. This is a global fixed rule for SCRUM-99, not a new per-resource policy
or administrator override. Existing clients tolerate additional response fields.
No account-specific counts or other users' information are exposed.

Creating a third reservation returns `409 RESERVATION_LIMIT_REACHED` in the
existing `{ "detail": { "code", "message", "fieldErrors": [] } }` envelope.
The message explains the maximum and that cancellation or a reservation ending
can free capacity. The frontend already displays this server message. Existing
authentication, resource, time-validation, and initial overlap checks retain
their precedence. A competing request can lose either the account-cap race or
the resource-overlap race; neither outcome creates a partial booking.

## Shared transaction contract for SCRUM-88

`app.modules.reservations.account_limit.enforce_account_reservation_limit(db,
user_id)` is the shared write guard. The account ID comes from verified identity
or verified server-side offer ownership, never an untrusted request-body owner.

For each **new** reservation:

1. Use a PostgreSQL SQLAlchemy Session with `READ COMMITTED` and autocommit off.
2. Call the guard before staging the candidate reservation and before taking
   offer/allocation row locks. The guard validates the account ID and transaction
   mode, then takes `pg_advisory_xact_lock(-user_id)`. Negative single-bigint
   advisory keys in this database are reserved for this account guard. Full
   positive bigint IDs map without collisions; no Backend user-row lock or
   cross-service transaction is needed.
3. The guard flushes earlier pending writes, reads current server time **after**
   acquiring the lock, and counts reservations in a separate SELECT. Separate
   statements with `READ COMMITTED` ensure a waiter sees the prior holder's
   commit. An account with no reservation rows is protected too.
4. After the guard succeeds, validate/lock the real pending offer as required by
   SCRUM-88 and create the reservation, transfer the protected allocation, and
   persist the offer transition and replay result in that **same transaction**.
   Recheck offer expiry after waiting. Do not route a claim through ordinary
   direct booking: its own protected allocation would appear as an overlap.
5. Commit only after all writes succeed. Roll back the whole transaction on
   rejection or failure. The guard never commits or rolls back for its caller;
   PostgreSQL releases its lock at the caller's transaction end. Direct booking
   reacquires and recounts if its existing bounded deadlock retry is needed.

A successful claim retry must return the stored result without checking capacity
for another reservation. A stored-result lookup may occur before the guard, but
the claim implementation must recheck its state under the account/offer locks
before performing a new mutation. Keep account → offer/reservation → allocation
lock ordering consistent. Never commit between the guard and the mutation, and
do not substitute an unlocked policy read or a process-local mutex for the guard.
All new booking/claim writers in Reservation must opt into this shared guard;
arbitrary SQL writes are not constrained by it.

PostgreSQL references: [transaction advisory locks](https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS)
and [READ COMMITTED snapshots](https://www.postgresql.org/docs/16/transaction-iso.html#XACT-READ-COMMITTED).

## Scope and verification

This task changes Reservation direct booking, the booking-rules response, the
shared guard, and tests. No database migration, resource policy table, frontend
routing switch, Backend legacy-booking change, or offer endpoint is introduced.
The existing user index supports the count, and resource exclusion constraints
remain the final authority for overlapping capacity claims.

The default development routing may still point at Backend's legacy reservation
storage. To exercise this feature through the browser, use the existing
coordinated Reservation-service cutover described in `reservation-service/README.md`;
do not switch routing without coordinating booking storage and catalog reads.

`tests/test_account_limit.py` uses real migrations and isolated PostgreSQL schemas
to cover counting boundaries, existing over-limit history, full bigint IDs,
independent accounts, concurrent bookings, transaction rollback, waiting-time
refresh, and rejected unsafe transaction modes. It also races direct booking
against a **claim transaction harness** that uses the shared guard and transfers
an actual allocation. The harness verifies capacity serialization and preserves
an untouched pending hold when rejected. It does **not** verify an actual offer
endpoint's ownership, expiry, state transitions, or replay behavior: that code is
absent from this checkout and belongs to SCRUM-88. Full booking-versus-endpoint
verification remains required when that implementation is integrated.

Run from `reservation-service/`, with dependencies installed and distinct valid
test-only `BACKEND_INTERNAL_TOKEN` and `WAITLIST_INTERNAL_TOKEN` values:

```text
python -m pytest tests -q
```

Set `MIGRATION_TEST_DATABASE_URL` to a disposable PostgreSQL test server and
`DATABASE_URL` to a valid service test URL. Without the migration test URL,
PostgreSQL tests skip; skipped tests do not verify serialization. The isolated
Compose test stack in the Reservation README supplies the required configuration.

### Real HTTP account-limit verification

`integration/test_account_limit_integration.py` exercises the real Backend and
Reservation processes with real bearer login, account/resource API reads, and
PostgreSQL writes. Every scenario creates fresh fictional accounts, so it neither
depends on nor consumes the seeded accounts' booking capacity. Administrator
accounts are provisioned by promoting only a newly registered test fixture in
the isolated Backend database; public registration and product permissions are
unchanged. Cancellation is tested through the existing student cancellation API.

The HTTP tests verify the cap for both roles across rooms, equipment, and
different dates; policy publication; unchanged database snapshots on rejection;
cancellation with preserved history; and concurrent booking requests starting
with either zero or one existing reservation. They inspect all allocations on
the scenario's unique resources to detect partial writes, including orphan claims.
No application dependency, HTTP response, or server clock is mocked.

From the repository root, with both services' test dependencies installed and
`CI_POSTGRES_URL` selecting a disposable database named `reservation_ci`, run:

```text
python reservation-service/ci/verify.py
```

The existing CI verifier runs the service suite, creates fresh
`backend_integration` and `reservations_integration` databases, applies migrations,
seeds fictional accounts/resources, and starts Backend plus **two** Reservation
processes sharing Reservation storage. It runs the authenticated smoke and the
new HTTP tests, then stops its application processes. It refuses existing
integration databases and occupied ports (`8000`, `8002`, `8003`) rather than
overwriting data or testing an unrelated service. Test databases belong on an
isolated throwaway PostgreSQL server; no user database is reset.

The concurrency test accepts `LIVE_RESERVATION_REPLICA_API_URL` for its second
process; CI supplies it. Without that optional value, both clients use
`LIVE_RESERVATION_API_URL`, testing separate concurrent HTTP requests to one
service process. The live database-name restrictions from `LiveServiceTestCase`
still apply. This verifies direct bookings only; the real SCRUM-88 offer endpoint
remains a separate integration dependency.

Validation on November 13, 2026: the CI verifier exited successfully with
**392 service tests passed** and **4 live HTTP tests passed** (the existing
authenticated smoke plus three new account-limit tests), with no skipped tests.
The live concurrency scenarios used both Reservation processes. Ruff passed for
the verifier and new integration test. PostgreSQL servers and Python tooling were
temporary, separate from the development environment; application-process cleanup
also completed successfully on Windows.
