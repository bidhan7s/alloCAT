# SCRUM-89 — Offer closure and queue continuation

This is a proposed shared contract for peer agreement before dependent
implementation. The endpoints below are not supplied by SCRUM-86 or SCRUM-88.
The existing [protected offer contract](scrum-87-protected-offers.md) and
[claim and leave contract](scrum-88-claim-leave-coordination.md) remain in force.

Reservation's terminal caller uses this shape provisionally. This delivery
slice supplies no Waitlist closure endpoint or retained state endpoint. Simulated
peer responses verify only the caller; peer agreement and real integration
remain unverified. Missing or incompatible endpoints keep delivery `REQUIRED`.
Do not enable public claims on the strength of caller tests alone.

## Service boundary

Reservation owns offer decisions, capacity holds, cleanup and queue continuation.
Waitlist owns entry state and validates the saved selection and acknowledgment.
Calls use `Authorization: Service <WAITLIST_INTERNAL_TOKEN>` and the validation,
timeouts, error envelope and credential rules in
[SCRUM-98](scrum-98-internal-service-contract.md). Human bearer tokens cannot
authorize these operations. No call reads another service's tables or holds a
local database lock while waiting for HTTP.

SCRUM-88 already provides Reservation's leave marker, internal leave decision
endpoint and claim delivery retries. Its Waitlist claim endpoint and coordinated
public offered leave path keep their existing contract. This document adds the
terminal outcome operation and retained state read, not replacement claim or
leave protocols. These shapes need agreement with the affected service owner.

## Waitlist receiver implementation

The receiver additions below are proposed alongside the existing SCRUM-100
claim/leave implementation. They are not already supplied by that contract.
Preserve its claim route, coordinated public leave path, and saved selection
and acknowledgment behavior when adding these operations.

| File or area | Required receiver change |
| --- | --- |
| `waitlist/app/internal_router.py` | Add `POST /close-offer` to the existing `/api/v1/internal/waitlists` router, using its service authentication and `WaitlistRoute`. Add `POST /offer-state` for the separate retained state read described below. Routes validate input/output and delegate business decisions to services. |
| `waitlist/app/internal_schemas.py` | Add closure request/response and state read response models. Reuse the existing strict UUID and decimal bigint ID types and reject extra fields. Closure requests add the four allowed outcomes; successful closure responses echo the complete request plus the actual terminal status. State reads use only the binding tuple. |
| New feature service, for example `waitlist/app/offer_closure_service.py` | Implement locked binding validation, terminal transitions, repeat handling and current state reads. Reuse SCRUM-100's `offer_binding.py` helper where it meets this contract, including validation against the original successful selection and acknowledgment. Keep business rules out of routes and schemas. |
| `waitlist/app/repository.py` | Reuse existing operation reads and entry locking. Add a narrow query only if the new service needs one. Keep FIFO selection, active queue membership and existing public list selection behavior unchanged. |
| `waitlist/app/schemas.py` | Extend `WaitlistItem.status` to accept all existing stored statuses, including `CLAIMED` and `OFFER_EXPIRED`. Any returned terminal item has `position: null`; terminal entries never participate in active position ranking. |
| `waitlist/tests/` | Add focused receiver service and endpoint checks for the cases listed below. Retain existing claim/leave and selection/acknowledgment regression checks. |

`close-offer` is required for the current provisional terminal delivery caller.
`offer-state` is a distinct read required before retained-offer reconciliation
and claim enablement; terminal delivery does not call it. Implementing only the
closure route does not complete that retained-state dependency. Neither route
selects the next student or changes Reservation capacity. Queue continuation
remains in Reservation.

Existing Waitlist storage already supports `CANCELLED`, `OFFER_EXPIRED` and
`CLAIMED`. No migration, new operation type, new credential or generic retry
table is expected for these receiver additions. Preserve the historical
selection/acknowledgment rows; do not add `CLOSE` records to the existing
`SELECT`/`ACKNOWLEDGE` operation table. Apply entry changes atomically, commit
before returning success, and leave matching retries' timestamps unchanged.

## Terminal outcome request

`POST /api/v1/internal/waitlists/close-offer`

```json
{
  "operationId": "06656902-8cc1-4bd7-b61c-5262df91e0bd",
  "entryId": "42",
  "offerId": "73",
  "outcome": "EXPIRED"
}
```

`operationId` is the original saved selection UUID, not a new closure UUID.
IDs are positive decimal strings within PostgreSQL bigint range. Reject extra
fields. Allowed outcomes and their source are:

| Outcome | Committed Reservation source | Waitlist target |
| --- | --- | --- |
| `DECLINED` | `DECLINED`, reason `RECIPIENT_DECLINED` | `CANCELLED` |
| `EXPIRED` | `EXPIRED`, reason `TTL_ELAPSED` | `OFFER_EXPIRED` |
| `LEFT` | `INVALIDATED`, reason `WAITLIST_ENTRY_NOT_ACTIVE`, with the immutable leave marker | `CANCELLED` |
| `INVALIDATED` | Previously ready offer invalidated for a confirmed reason other than leave | `OFFER_EXPIRED` |

Reservation derives the outcome from its committed offer, never client supplied
state or a failed dependency. `INVALIDATED` retains its precise reason in
Reservation history. This operation closes acknowledged offers; it does not
invent an acknowledgment for an offer that never reached that stage.

Waitlist validates the UUID, entry and offer against the immutable successful
acknowledgment and saved selection, including owner and exact queue identity.
Lock the entry and recheck the binding before changing state. Preserve the
selection and acknowledgment records and their historical response bodies.

| Current matching entry | Result |
| --- | --- |
| `OFFERED` | Change to the requested target and commit before success. |
| Requested terminal target | Replay success without another state change. |
| `CANCELLED`, with an expiry or invalidation request | Return success with actual `CANCELLED`; a completed leave remains cancelled. |
| `CLAIMED` | Return `409 WAITLIST_ENTRY_NOT_ACTIVE`; never cancel or expire it. |
| `WAITING`, or another incompatible terminal state | Return `409 WAITLIST_ENTRY_NOT_ACTIVE`; do not restore or overwrite it. |
| Missing or mismatched selection/acknowledgment binding | Return `409 OPERATION_CONFLICT`; do not mutate an entry. |

Success is `200` with the same `operationId`, `entryId`, `offerId` and `outcome`,
plus `status`, the actual `CANCELLED` or `OFFER_EXPIRED` result. Reservation
validates every binding value and the permitted status before marking delivery
complete. `DECLINED` and `LEFT` share the existing `CANCELLED` state; the precise
offer outcome remains in Reservation history.

Example success for the expiry request above:

```json
{
  "operationId": "06656902-8cc1-4bd7-b61c-5262df91e0bd",
  "entryId": "42",
  "offerId": "73",
  "outcome": "EXPIRED",
  "status": "OFFER_EXPIRED"
}
```

The caller checks the exact response shape. Do not omit the echoed outcome,
change ID types, or append fields. A verified expiry/invalidation request may
instead return `status: CANCELLED` when the matching entry already left, as
specified in the transition table. Decline and leave require `CANCELLED`.

Identical retries use the same body. The immutable acknowledgment binding and
monotonic entry state provide repeat safety; no new generic operation table or
rewrite of acknowledgment history is required. A changed binding is always a
conflict. Transport, storage or response validation failure is retryable, never
successful closure or an empty queue.

## Retained offer state read

`POST /api/v1/internal/waitlists/offer-state`

Body contains only the same `operationId`, `entryId` and `offerId` tuple. Apply
the same authentication and binding checks as closure. This operation reads
current state and changes no entry or operation history. Return `200` with that
tuple and `status`, one of `OFFERED`, `CLAIMED`, `CANCELLED` or `OFFER_EXPIRED`.
An unexpected `WAITING` state returns `409 WAITLIST_ENTRY_NOT_ACTIVE`; a missing
or mismatched acknowledgment returns `409 OPERATION_CONFLICT`.

Keep public claims disabled while checking retained pending offers and cutting
over to the coordinated leave path. A verified `CANCELLED` entry causes the
pending local offer to receive its immutable leave marker using SCRUM-88's
locking and timestamp rules. The worker then invalidates it and delivers `LEFT`.
Do not depend on another public leave request to finish the repair.

A verified `OFFER_EXPIRED` entry requires local pending offer invalidation and
reconciliation. A `CLAIMED` entry paired with a local `PENDING` offer is an
inconsistency to resolve, not permission to release capacity or create a booking.
Failed reads and conflicts remain unresolved and block claim enablement for an
unverified retained stack. A historical acknowledgment replay is not this read.

## Public decline

`POST /api/v1/reservations/offers/{offer_id}/decline` uses the existing current
account check and derives ownership from that account. No request body is
required. Return `200` with `id`, `status: DECLINED` and the original `closedAt`.
Missing and foreign offers both return `404 OFFER_NOT_FOUND`. A saved owned
decline replays success even after expiry. Other nonpending states return
`409 OFFER_NOT_DECLINABLE`; a pending recorded leave returns
`409 WAITLIST_ENTRY_NOT_ACTIVE`; a pending offer at or beyond its stored expiry
returns `409 OFFER_EXPIRED`. Rejections leave storage unchanged. Storage failure
returns retryable `503 DECLINE_STORAGE_UNAVAILABLE`.

For a useful interval, decline changes the existing queue operation from
`COMPLETED` to `PROCESSING` and clears its finish time. Preserve the selection
attempt's `ACKNOWLEDGED` state and finish time, setting only reconciliation to
`REQUIRED`. Release the offer allocation and insert processing protection in
the same transaction. For insufficient time, close processing without a new
hold. Never label the acknowledged attempt `SKIPPED` or `CONFLICT`.

This local slice creates no new attempt and performs no terminal delivery.
Later delivery must verify success before a separately implemented continuation
can prepare a fresh attempt. Existing preparation is blocked by `REQUIRED` and
does not advance an `ACKNOWLEDGED` attempt even after that marker clears.

## Local closure and recovery

Only the authenticated recipient can decline a pending offer. Expiry uses the
stored `expires_at`, whose configurable five minute default already comes from
SCRUM-87. Do not recalculate or extend it during retries.

Follow the established operation, attempt, offer and allocation lock order.
Recheck offer state after locking. Only a still pending offer can be closed by
these cleanup paths. A claimed offer and its reservation allocation remain
untouched. Terminal outcomes and their timestamps never change on replay.

Commit offer closure, pending hold release and durable continuation intent in
one local transaction. When the interval remains useful, transfer protection
to queue processing in that transaction so another booking cannot take capacity
between recipients. When it is no longer useful, release protection and close
continuation locally without waiting for a remote service.

Persist required terminal delivery separately from local closure, reusing the
attempt's `reconciliation_status`. Worker scans must include closed offers and
completed or closed queue operations with outstanding delivery. The offer's
committed outcome determines the payload. Only verified success changes delivery
to `DONE`. A conflict remains `REQUIRED` and blocks further selection for that
continuation until resolved. It never reverses an accepted reservation.

Existing invalidated offers awaiting acknowledgment reconciliation must retain
their outstanding obligation. Missing acknowledgment binding is not success;
this closure operation cannot silently clear that separate recovery case.

## Pending expiry and leave cleanup

Scan pending expiry candidates with `status = PENDING AND expires_at <= as_of`,
which can use the existing partial pending expiry index. Scan pending entries
with a nonnull leave marker separately; no dedicated marker index is introduced.
Deduplicate IDs and process each in a separate local transaction. A failed
record rolls back and remains retryable without skipping other candidates.

After locking operation, attempt and offer, refresh state and server time.
A recorded leave closes the pending offer as `INVALIDATED` with reason
`WAITLIST_ENTRY_NOT_ACTIVE`, even when its expiry has also passed. Otherwise
`now >= expires_at` closes it as `EXPIRED` with reason `TTL_ELAPSED`. Preserve
the marker and readiness history. A stale candidate that has already been claimed
or otherwise closed is a no-op. Repeated passes preserve the first outcome.

Decline and cleanup share local pending closure and capacity protection logic.
Both retain the acknowledged attempt and mark reconciliation `REQUIRED`.
Useful intervals receive processing protection; insufficient or ended intervals
close processing without a new hold. The cleanup pass performs no HTTP calls,
terminal delivery or new selection attempt creation.

Run local cleanup on each existing worker poll before scheduling remote offer
work, including polls where an earlier remote pass is still running. A scan
failure is logged without sensitive exception text and retried next poll.
Run the existing queue operation time cleanup in this local polling path too,
so reopened processing protection is released independently of terminal delivery.
The operation may close while delivery remains `REQUIRED`; later verified
delivery marks `DONE` without reopening it or creating a new attempt.

## Queue continuation

Associate one durable continuation with the closed offer so concurrent cleanup,
decline retries and worker restart cannot advance it twice. Do not replay the
source cancellation/no-show as a fresh release, or resurrect the terminal offer.
Complete the previous entry's terminal delivery before selecting again.

Reuse SCRUM-86's `select` and `acknowledge` endpoints. Each new candidate attempt
gets a new persisted selection UUID before HTTP; retries reuse its saved UUID
and request. Preserve the original resource, queue start and queue end. Exclude
previously attempted entries as required by the existing selection rules.

Reuse SCRUM-87's account/resource eligibility, count-only cap check, protected
offer creation and acknowledgment flow. Recheck server time before continuing
and making the next offer ready. At or after original start, at least 15 minutes
must remain. Exactly 15 is allowed. Ended intervals receive no new offer.
An authoritative empty queue releases temporary protection; an outage remains
retryable while the interval is useful. No new advance endpoint is needed.

## Public state compatibility

Waitlist storage already permits `CLAIMED` and `OFFER_EXPIRED`. Its public item
schema must accept all stored states that its list/leave responses can return,
including these two, without weakening ownership or student access rules.
Terminal entries must not receive active queue positions. Queue history and
identifiers remain preserved. Offer buttons belong to SCRUM-90.

## Verification

Use real PostgreSQL for locking, allocation and persistence checks, and real
services for the final coordination checks.

### Waitlist receiver checks

1. Missing/wrong service credentials and human bearer tokens are rejected by
   both routes. Invalid UUIDs, nonstring/out-of-range IDs, unknown outcomes and
   extra fields fail validation without changing storage.
2. Verify every closure transition and replay in the table above, including
   `EXPIRED`/`INVALIDATED` delivered to an already `CANCELLED` matching entry.
   Responses contain exactly the saved binding, requested outcome and permitted
   actual status. Repeats preserve the entry's terminal state and timestamps.
3. Wrong UUID, entry or offer bindings return `OPERATION_CONFLICT`. Confirm the
   saved selection's owner and exact resource/start/end queue match the entry.
   A valid tuple with `WAITING`, `CLAIMED` or an incompatible terminal state
   returns `WAITLIST_ENTRY_NOT_ACTIVE` and does not overwrite that state.
4. Concurrent claim receipt, coordinated leave and closure serialize under the
   entry lock. A committed `CLAIMED` entry is never cancelled or expired.
   Closure cannot undo the Reservation booking; conflicts stay unresolved on
   the caller rather than being reported as successful delivery.
5. Simulate a committed receiver update followed by a lost response, then
   repeat after receiver restart. The same binding converges without duplicate
   state changes or edits to historical selection/acknowledgment responses.
6. Inject storage failure before commit. The entry remains unchanged and the
   response is a retryable service error, never successful closure.
7. `offer-state` returns the current matching entry state without mutation,
   including after closure or claim. It does not replay the historical
   acknowledgment's `OFFERED` response as current state.
8. Public response validation accepts `CLAIMED` and `OFFER_EXPIRED`. Any returned
   terminal item has no active position; existing student/owner restrictions,
   active list selection and FIFO behavior remain unchanged.

Run the existing Waitlist suite with `python -m pytest tests -q` from `waitlist/`
against an isolated PostgreSQL test database. Skipped database tests do not
verify these transitions. After receiver integration, run real service checks
for decline, expiry, leave, claim protection, missing/lost responses and restart.
Reservation's simulated-peer tests alone do not verify either receiver route.

### Reservation and integrated checks

1. Only the recipient can decline; repeat decline preserves the saved outcome.
2. Expiry at the stored deadline and leave marker cleanup close only pending
   holds. Claim versus decline/expiry/leave preserves the winning decision.
3. Closure and replacement protection are atomic. A competing booking cannot
   take the interval between recipients, and accepted capacity is never released.
4. Lost closure responses and worker restart converge without duplicate queue
   advancement. Outages do not prevent local interval end cleanup.
5. Matching terminal retries succeed; wrong bindings and claimed entries remain
   unchanged. Saved selection and acknowledgment responses remain immutable.
6. Retained state reads detect earlier cancellation without a client retry;
   unknown state or failure keeps the public claim gate closed.
7. Subsequent selection preserves exact queue and FIFO behavior, rechecks
   eligibility and time, and creates no offer after end or below 15 minutes.
8. Public serialization accepts every resulting queue state and terminal entries
   have no active position. Existing ownership and access tests still pass.
