# SCRUM-100 — Scheduled completion and Waitlist claim coordination

## Scope and ownership

The current SCRUM-100 Jira description assigns Abinash scheduled completion and
the Waitlist side of the merged SCRUM-88 claim/leave contract. Reservation's
claim transaction, leave decision endpoint, leave marker migration and claim
delivery worker already exist. This task consumes them; it does not implement
SCRUM-89 offer expiry/decline/marked-hold cleanup or SCRUM-90 offer UI.

Following the review on PR #53, this task also supplies Waitlist's two receivers
for the [SCRUM-89 offer closure contract](https://bitbucket.org/cs3398-enceladus-f26/allocat/src/SCRUM-89-expire-and-decline-offers-witho/specs/scrum-89-offer-closure.md).
Reservation continues to own closure decisions, capacity release, retained-offer
reconciliation and queue continuation. These receiver additions do not enable
claims or add storage, credentials or new operation types.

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

## Offer closure receipt and current state

Both new routes use the existing service-authenticated internal Waitlist router.
They reject extra fields and reuse strict selection UUID and decimal bigint IDs.
They lock and refresh the entry, then validate its saved successful selection
and acknowledgment, original owner and exact resource/start/end queue. Historical
selection and acknowledgment rows remain unchanged.

`POST /api/v1/internal/waitlists/close-offer` accepts the claim binding tuple plus
`outcome`: `DECLINED`, `LEFT`, `EXPIRED` or `INVALIDATED`. It commits before
returning exactly that request plus the actual terminal `status`.

| Current matching entry | Closure result |
| --- | --- |
| `OFFERED` | `DECLINED`/`LEFT` becomes `CANCELLED`; `EXPIRED`/`INVALIDATED` becomes `OFFER_EXPIRED`. |
| Requested terminal target | Replay success without changing timestamps. |
| `CANCELLED` | Preserve cancellation, including when receiving expiry/invalidation; return actual `CANCELLED`. |
| `CLAIMED`, `WAITING` or incompatible terminal state | `409 WAITLIST_ENTRY_NOT_ACTIVE`; no mutation. |
| Missing or mismatched history/binding | `409 OPERATION_CONFLICT`; no mutation. |

`POST /api/v1/internal/waitlists/offer-state` accepts only `operationId`, `entryId`
and `offerId`. It returns exactly that tuple plus the current `OFFERED`, `CLAIMED`,
`CANCELLED` or `OFFER_EXPIRED` status, without modifying entries or history. A
matching `WAITING` entry returns `WAITLIST_ENTRY_NOT_ACTIVE`; binding failures
return `OPERATION_CONFLICT`. A historical acknowledgment is never used as the
current state response.

Database availability/lock failures return the existing retryable
`503 WAITLIST_STORAGE_UNAVAILABLE` response. Failed transactions roll back and
do not report successful delivery. No receiver calls another service, releases
capacity or selects a subsequent queue entry.

Public Waitlist items accept all five existing stored states. Terminal items
always serialize with `position: null`; the active-only personal list and FIFO
ranking queries retain their existing behavior.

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

Receiver checks are `waitlist/tests/test_offer_closure.py`,
`test_offer_closure_endpoints.py` and the public compatibility cases in
`test_endpoints.py`. They exercise transitions, terminal retries, immutable
history, exact bindings, current state reads, authentication, validation,
rollback and concurrent claim/leave/closure transactions against PostgreSQL.

`reservation-service/tests/test_live_offer_closure.py` requires SCRUM-89's caller
modules as well as these receivers. With both PRs present it starts real
services, verifies all four outcomes, simulates a response lost after receiver
commit, restarts receiver and delivery processes, and verifies queue continuation
only after delivery. It also checks retained-offer repair and protection of
claimed reservation capacity. On a SCRUM-100-only tree this module explicitly
skips because the SCRUM-89 caller is absent; that skip is not integration evidence.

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

### Receiver integration verification — November 19, 2026

- **Waitlist:** full suite, **524 passed**, no skips. The added receiver and
  public compatibility checks account for 106 tests. The receiver persistence
  group also passed separately after strengthening its concurrent-leave assertion
  (**45 passed**).
- **Existing live claim/leave regression:** **3 passed**, no skips, using the
  SCRUM-100 source tree and real services.
- **New live closure integration:** **8 distinct cases verified**, no database
  skips, using an isolated source copy containing these exact four Waitlist
  application files and the SCRUM-89 PR #54 Reservation changes. The initial run
  reported **7 passed, 1 failed** because the invalidation fixture supplied
  `RESOURCE_UNAVAILABLE`, which is not an allowed stored closure reason. After
  correcting the fixture to the existing `RESOURCE_INELIGIBLE` value, its
  focused rerun passed (**1 passed, 7 deselected**). No receiver or Reservation
  application change was needed for that test-fixture correction.
- **Ruff:** all Waitlist code and the new Reservation integration test passed.

The integration cases cover decline, expiry, abandoned leave and invalidation;
lost closure responses, receiver/worker restart and one subsequent FIFO offer;
retained cancellation/expiry repair; and preservation of claimed capacity.
SCRUM-89 source was read through Bitbucket and overlaid only in the local runtime
copy; the user's branch and Reservation application files were not changed.

Verification used the existing disposable PostgreSQL 16 test cluster on loopback
with UTC sessions, isolated schemas/databases and temporary service ports. The
development database, private environment files and claims-enable flag were not
changed. No database reset or migration change was required.
