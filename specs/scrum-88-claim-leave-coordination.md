# SCRUM-88 claim and waitlist leave coordination

## Race rule

Reservation owns the decision between accepting an offer and leaving its offered
queue entry. Both operations lock the same local offer, using queue operation
before offer lock ordering. The first committed decision wins.

| First committed decision | Later operation |
| --- | --- |
| Leave marker | Claim rejects with `409 WAITLIST_ENTRY_NOT_ACTIVE`. |
| Claim | Leave cannot cancel the entry or reservation. Repair the entry to `CLAIMED` and reject leave. |

A standalone Waitlist read is not sufficient. An earlier successful
acknowledgment is not current eligibility. No transaction spans the two databases.
Once enabled, all public leaves of `OFFERED` entries must use this coordination
path. Enable the coordinated leave path before enabling the public claim route.
Existing `WAITING` leave and selection/acknowledgment locking remain unchanged.

Before enabling claims against retained offers, reconcile any preexisting
`PENDING` offer whose queue entry was already cancelled through the old leave
path. Read through owning service APIs and record the local leave marker; never
read another service's tables. Keep claims disabled during this check and the
leave route cutover. A fresh isolated test stack has no historical mismatch to
repair. An unverified retained stack is not safe to enable merely because the
new route is installed.

## Local storage

Add nullable `offers.leave_requested_at` in Reservation's SCRUM-88 migration.
The marker uses server time and is immutable after first write. It may exist
only on `PENDING`, `DECLINED`, `EXPIRED` or `INVALIDATED` offers and must be at or
after `ready_at`. It cannot coexist with `CLAIMED` or `claimed_at`.

A marked pending offer still owns its hold. SCRUM-88 rejects claims without
releasing capacity. SCRUM-89 invalidates the marked offer, releases only its
pending hold and advances the original queue. A crash or missing client retry
must not leave a marked offer protected forever once SCRUM-89 is integrated.

For successful claims, reuse the selection attempt's existing
`reconciliation_status` (`REQUIRED` then `DONE`). A `CLAIMED` offer identifies
this obligation as delivery of the claim outcome. Scan claimed offers joined
to their attempts with `REQUIRED`; do not filter only unfinished queue operations,
since their operation is already `COMPLETED`. Other existing reconciliation
reasons retain their behavior. No new generic operation table is required.

## Offered leave request

New internal endpoint in Reservation:

`POST /api/v1/internal/offers/{offer_id}/leave`

Body: `{"operationId":"<selection UUID>","entryId":"42","userId":"17"}`.
The offer ID is in the path. Use decimal string IDs and reject extra fields.
Validate the tuple against stored offer and selection data. Only Waitlist may
invoke this endpoint, using `Authorization: Service <RESERVATION_INTERNAL_TOKEN>`.
Add this distinct opaque credential to the two services' settings and stack
configuration. Validate it at startup, compare it safely, and never log it.
User bearer tokens and the other internal service credentials grant no access.

In one local transaction, lock queue operation then offer. A matching `PENDING`
offer receives its first `leave_requested_at`, including when its TTL has passed
but cleanup has not run. Keep state, interval and allocation unchanged. A retry
preserves the original marker. For a matching terminal offer return its current
outcome without resurrection. For `CLAIMED`, return that outcome without mutation.
`AWAITING_ACK` is a binding conflict for this endpoint. Return:

```json
{"operationId":"<selection UUID>","entryId":"42","offerId":"73","outcome":"LEAVE_RECORDED"}
```

Other 200 outcomes are `CLAIMED` and `CLOSED` (declined, expired or invalidated).
Return `409 OPERATION_CONFLICT` for a missing or mismatched binding. Outages and
malformed responses are retryable 503 failures, never permission to cancel.

## Public leave sequence

1. Waitlist verifies the current student and owned entry. Resolve an offered
   entry's offer and selection UUID from its existing successful acknowledgment.
2. End the initial read transaction before making HTTP calls. Hold no Waitlist
   row lock while calling Reservation.
3. For an `OFFERED` entry, call Reservation's internal leave endpoint with the
   verified owner and durable binding. On failure leave the entry unchanged and
   return a retryable error. Never fall back to cancelling locally.
4. Lock and refresh the entry. Revalidate its binding. `LEAVE_RECORDED` or `CLOSED`
   permits `OFFERED -> CANCELLED`. Repeat `CANCELLED` returns its saved state.
   `CLAIMED` causes `OFFERED -> CLAIMED` and a committed repair, followed by
   `409 WAITLIST_ENTRY_NOT_ACTIVE` to the public caller. Do not roll back the
   repair merely because the public result is a domain rejection.
5. A `WAITING` entry can still be cancelled under its existing row lock without
   a remote call. If it becomes `OFFERED` before that lock is acquired, release
   the transaction and take the coordinated offered path instead. Never make
   an offered entry `CANCELLED` through the old local shortcut.

A leave whose marker committed but whose response was lost replays that marker.
A crash before the final Waitlist write leaves a blocked claim and a recoverable
offered entry. Public retry completes cancellation; SCRUM-89 must also reconcile
marked entries without depending on a client retry. Cancellation never reverses
an accepted reservation.

## Recording the winning claim

New internal endpoint in Waitlist:

`POST /api/v1/internal/waitlists/claim`

Use existing `Authorization: Service <WAITLIST_INTERNAL_TOKEN>`. Body:
`{"operationId":"<selection UUID>","entryId":"42","offerId":"73"}`.
The UUID is the existing selection UUID. Validate it against the immutable saved
successful acknowledgment, not an invented new operation. Validate entry owner
and queue against the saved selection. Lock the entry, then atomically change
`OFFERED -> CLAIMED`. Return the same tuple with `"status":"CLAIMED"`.

For an already `CLAIMED` matching entry, replay success. Never restore
`CANCELLED`, `OFFER_EXPIRED` or `WAITING`; return
`409 WAITLIST_ENTRY_NOT_ACTIVE`. Mismatched binding returns
`409 OPERATION_CONFLICT`. Reuse the acknowledgment record and entry state for
deduplication. Do not mutate the recorded acknowledgment response or extend the
operation type constraint just for this endpoint.

Reservation calls this endpoint only after its claim transaction commits, with
no local row locks held. Then mark the attempt `DONE` in a new transaction after
a matching success. A dedicated pass in the existing offer worker retries
`REQUIRED` claimed outcomes, including when the client never retries. Lost
responses repeat the same tuple. Public replay may also attempt delivery, but
must return the saved reservation even if delivery is unavailable.

An outage after local success cannot undo the booking or turn its public result
into failure. A domain conflict preserves `REQUIRED`, reports the inconsistency
and does not release the reservation. With the coordinated leave path enabled,
a genuine winning claim cannot race into a local queue cancellation.

## Boundaries and verification

This Reservation delivery slice implements only Reservation storage, the internal
leave decision endpoint and claim delivery retries. The Waitlist endpoint and
offered leave routing are supplied separately by the Waitlist implementation.
Keep `RESERVATION_CLAIMS_ENABLED=false` until integration and retained offer
reconciliation are verified. Share `RESERVATION_INTERNAL_TOKEN` with that caller
through environment configuration, never through source or reports. A missing
Waitlist claim endpoint leaves delivery `REQUIRED`, without undoing the booking.
Reservation tests with simulated HTTP responses do not prove the peer's behavior.

SCRUM-88 includes the leave marker, both narrow internal endpoints, offered leave
routing, claim outcome delivery and recovery. SCRUM-89 owns marked offer cleanup,
decline, expiry, subsequent queue selection and terminal queue reconciliation.
No cleanup may release an allocation now owned by a claimed reservation.

Test both winners using real services and PostgreSQL. Also test acknowledgment
versus leaving a formerly waiting entry, lost leave response, crash before queue
cancellation, lost claim completion response, worker restart, unauthorized callers
and changed binding identifiers. Claim outcome delivery must converge to one
reservation and a `CLAIMED` queue entry without another client request. Slice 1
does not claim automatic abandoned hold cleanup until SCRUM-89 is implemented.
