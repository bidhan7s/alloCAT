# SCRUM-100 — Scheduled completion and Waitlist claim coordination

## Scope and ownership

The current SCRUM-100 Jira description assigns Abinash scheduled completion and
the Waitlist side of the merged SCRUM-88 claim/leave contract. Reservation's
claim transaction, leave decision endpoint, leave marker migration and claim
delivery worker already exist. This task consumes them; it does not implement
SCRUM-89 offer expiry/decline/marked-hold cleanup or SCRUM-90 offer UI.

## Scheduled completion

The existing Reservation worker polls for completions alongside no-shows every
30 seconds. Completion runs independently when a no-show or offer pass fails.
Each candidate is processed in its own transaction, locking the reservation
before its allocation, then rechecking state and the scheduled end.

At `end_time <= as_of`, an `ACTIVE` room with a saved check-in becomes
`COMPLETED`. A `CONFIRMED` equipment reservation, identified by its saved null
check-in deadline, also becomes `COMPLETED`. Both current booking and offer-claim
writers persist room deadlines and null equipment deadlines. Completion needs
no live catalog call and introduces no equipment pickup, return or no-show rule.
It represents the end of the equipment booking interval only.

`completed_at`, reservation `released_at` and allocation `released_at` receive
the same processing timestamp and commit atomically. The worker preserves the
original booking interval, check-in record, join history, cancellation and
no-show timestamps. Terminal states and unchecked rooms are not completed.
Repeated passes do not change timestamps. The ended interval creates no new
queue protection or offer, and adjacent bookings retain their own allocation.

Existing columns and allocation consistency constraints suffice. No migration,
schema rewrite or database reset is required.

## Waitlist claim receipt

`POST /api/v1/internal/waitlists/claim` uses the existing
`Authorization: Service <WAITLIST_INTERNAL_TOKEN>` credential. Body:

```json
{"operationId":"<selection UUID>","entryId":"42","offerId":"73"}
```

The endpoint locks the entry and validates the tuple against its successful
acknowledgment and original selected owner/resource/interval. It commits
`OFFERED -> CLAIMED` and returns the same tuple with `"status":"CLAIMED"`.
Matching retries replay success without modifying timestamps. Missing/mismatched
bindings return `409 OPERATION_CONFLICT`; matching entries already `WAITING`,
`CANCELLED` or `OFFER_EXPIRED` return `409 WAITLIST_ENTRY_NOT_ACTIVE`.

Selection and acknowledgment records remain unchanged. In particular, replaying
an acknowledgment still returns its original `OFFERED` response. Claim receipt
needs no new operation type or deduplication table. Reservation's existing
`REQUIRED`/`DONE` delivery pass repairs a lost claim response after restart.

## Public leave coordination

Waiting entries retain local, locked cancellation. Offered entries resolve their
saved binding, end the local transaction, and call Reservation's existing
`POST /api/v1/internal/offers/{offer_id}/leave`. No Waitlist row lock or transaction
is held during HTTP. After a verified response, Waitlist locks and refreshes the
entry, revalidates the binding and applies the winning decision:

| Reservation outcome | Waitlist result |
| --- | --- |
| `LEAVE_RECORDED` / `CLOSED` | Cancel an offered entry; preserve history. |
| `CLAIMED` | Commit the entry's repair to `CLAIMED`, then return public 409. |
| Timeout, outage, service auth failure, malformed/mismatched response | Retryable 503; leave entry unchanged. |

There is no fallback to local cancellation for an offered entry. The first
committed Reservation decision wins; a leave cannot cancel an accepted booking.
An already cancelled entry retains its existing idempotent public leave result.

Configure `RESERVATION_INTERNAL_TOKEN` in Waitlist to match Reservation's distinct
credential. Root development Compose passes it to both services. Waitlist
validates configured values and rejects reuse of its queue credential. Unset
values keep offered leaves fail-closed with retryable 503; waiting leaves and
startup remain usable during staged integration. The HTTP client uses the
existing Reservation origin and bounded timeout, sends no bearer token, and
does not follow redirects. Secrets never belong in committed environment files.

Keep the existing claims flag disabled for retained installations until their
earlier locally cancelled offers are reconciled as described in the
[SCRUM-88 cutover contract](scrum-88-claim-leave-coordination.md). This task does
not enable claims or change deployment routing. SCRUM-89 still owns cleanup of
pending marked holds and automatic queue advancement after an abandoned leave.

## Verification

Run `python -m pytest tests -q` separately from `reservation-service/` and
`waitlist/`, with their dependencies installed. Set
`MIGRATION_TEST_DATABASE_URL` to an isolated PostgreSQL server; database tests
create their own schemas/databases. Reservation also needs `DATABASE_URL` and
distinct test-only Backend/Waitlist service tokens. The live coordination suite
starts real Backend, Reservation and Waitlist processes on temporary loopback
ports, uses real login credentials and inspects the isolated database outcomes.
It tests both ordered winners and a concurrent race, receiver commits with lost
responses, peer/worker restarts, authorization and preserved reservation holds.

Focused checks are `tests/test_completion.py`, `tests/test_worker.py` and
`tests/test_live_claim_coordination.py` in Reservation; and
`tests/test_claim_coordination.py`, `tests/test_internal_endpoints.py` and
`tests/test_internal_acknowledgment.py` in Waitlist. Skipped database tests do not
verify these contracts.

### Local verification — November 17, 2026

- **Waitlist:** full suite, **418 passed**, no skips.
- **Reservation:** **523 distinct tests verified** across the 21 focused tests
  and 502 remaining regression tests, including successful reruns. The initial
  remaining regression run reported 493 passes, eight timestamp-format failures
  and one live-startup error. The native disposable PostgreSQL server had
  inherited `America/Chicago`; aligning it with the Compose test server's UTC
  timezone and rerunning the affected group gave **13 passed**. The focused
  suite's separate restart timeout also passed on rerun with the test harness's
  bounded 30-second readiness allowance. No application changes were made to
  resolve these environment issues, and no database tests were skipped.
- **Ruff:** changed Reservation modules/tests and all Waitlist code passed.
- **Configuration:** parsed development Compose and verified that Reservation
  and Waitlist receive the same leave-decision credential setting.

Verification used a fresh PostgreSQL 16 instance under local ignored runtime
storage, isolated test schemas/databases, and temporary loopback service ports.
The development database, private environment files and claims-enable flag were
not changed. The temporary database server was stopped after verification.
