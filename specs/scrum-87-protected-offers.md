# SCRUM-87 — Protected queue processing and offers

## Service boundary

Offers and their allocations belong to Reservation. Queue selection and
acknowledgment follow [SCRUM-86](scrum-86-waitlist-internal-operations.md)
and its linked SCRUM-98 authentication/client contract. No transaction or
foreign key crosses service databases.

This contract fixes offer states, claimability, recovery ownership and the
notification readiness boundary. Account-limit policy and reservation-write
locking follow [SCRUM-99](scrum-99-account-reservation-limit.md). Offer-time
eligibility uses the count-only snapshot below; no missing or failed check
may be treated as eligibility.

## Queue-processing storage

All identifiers are local bigint primary keys unless stated otherwise. Times
are finite `timestamptz` values. Keep rows and identifiers as history; no cascade
deletion of processing operations, attempts, offers or released allocations.

`queue_processing_operations` stores one release workflow:

| Field | Rule |
| --- | --- |
| `id` | Database generated primary key. |
| `source_reservation_id` | Required local FK, unique. One initial workflow per cancelled/no-show reservation. |
| `release_reason` | `CANCELLATION` or `NO_SHOW`; matches the source transition. |
| `resource_id`, `queue_start`, `queue_end` | Copied from the locked source reservation; immutable exact queue identity. |
| `protected_start`, `protected_end` | Initial protection is `[max(release_time, queue_start), queue_end)`. Both null when release is already ended or has fewer than 15 minutes remaining; otherwise both required and ordered. Such a release closes without a hold. |
| `status` | `PROCESSING`, `AWAITING_ACK`, `COMPLETED`, or `CLOSED`. |
| `created_at`, `updated_at` | Server timestamps; creation time is preserved. |
| `finished_at`, `close_reason` | Finish time required for `COMPLETED`/`CLOSED`. Reason required only for `CLOSED`: `QUEUE_EXHAUSTED`, `INTERVAL_ENDED`, `INSUFFICIENT_TIME`, or `RESOURCE_INELIGIBLE`. |

`PROCESSING` owns one unreleased processing allocation. `AWAITING_ACK` owns
none itself: exactly one related `AWAITING_ACK` offer owns the protection.
`COMPLETED` means a related offer reached readiness, not that the reservation
was claimed or remote reconciliation completed. `CLOSED` owns no protection
and has no related live offer. A completed/closed initial workflow cannot be
restarted by repeating cancellation or no-show processing. Later decline and
expiry advancement belong to SCRUM-89 and must not reuse the initial release
as if it had just occurred.

`queue_selection_attempts` stores each immutable request and its progress:

| Field | Rule |
| --- | --- |
| `operation_id` | UUID primary key generated and committed before the first HTTP request. This is the SCRUM-86 operation ID. |
| `queue_processing_id` | Required local FK to the release workflow. |
| `attempt_number` | Positive integer; unique with `queue_processing_id`. |
| `excluded_entry_ids` | Required bigint array, initially empty, sorted and deduplicated. Immutable after insertion. |
| `status` | `PREPARED`, `SELECTED`, `OFFER_SAVED`, `ACKNOWLEDGED`, `SKIPPED`, `EMPTY`, `CONFLICT`, or `CLOSED`. |
| `selected_entry_id`, `selected_user_id` | Both null before selection or on empty result; both required after a candidate result is recorded. Backend/Waitlist IDs have no cross-service FK. |
| `result_code` | Nullable structured domain/reason code, such as `WAITLIST_ENTRY_NOT_ACTIVE`, `OPERATION_CONFLICT`, or `CAP_REACHED`; never raw exception text or credentials. |
| `reconciliation_status` | `NONE`, `REQUIRED`, or `DONE`, independent of local attempt/offer termination. |
| `created_at`, `updated_at`, `finished_at` | Server timestamps; finish time required for a terminal attempt. |

Terminal attempt states are `ACKNOWLEDGED`, `SKIPPED`, `EMPTY`, `CONFLICT` and
`CLOSED`. A partial unique index permits at most one unfinished attempt per
workflow. The request queue comes from immutable workflow fields. Selected
resource/times must match that queue before the candidate is recorded.
An offer's unique `selection_operation_id` references this attempt; its
recipient and entry must match the recorded candidate.

Persist `PREPARED` before selection. Persist the candidate before eligibility
checks. Creating the offer changes the attempt to `OFFER_SAVED` and operation
to `AWAITING_ACK` in the hold-transfer transaction. Successful local readiness
changes the attempt to `ACKNOWLEDGED` and operation to `COMPLETED` atomically.

A confirmed ineligible candidate terminates the attempt as `SKIPPED`; a new
attempt copies prior exclusions plus that entry and uses a new UUID. A confirmed
selection/acknowledgment domain conflict is recorded as `CONFLICT`; inspect the
local binding before proceeding. Never invalidate another workflow's offer.
For a no-longer-active candidate, exclude that entry on the next attempt.
An unexplained binding conflict remains blocked for reconciliation rather than
blindly advancing: set `reconciliation_status = REQUIRED` and create no further
attempt until that conflict is resolved. Required-service failures preserve the current attempt and
request, not a fabricated skip or empty result. A successful `entry: null`
marks the attempt `EMPTY` and closes the workflow as `QUEUE_EXHAUSTED`, releasing
protection in the same local transaction.

## Allocation ownership and atomic release

Add nullable `queue_operation_id` to `resource_allocations`. Replace the old
two-owner check with `num_nonnulls(reservation_id, offer_id, queue_operation_id)
= 1`. Preserve reservation matching, finite ordered ranges, and the existing
GiST exclusion constraint over every unreleased allocation regardless of owner.

Add local matching FKs for offer/operation allocations to their owner ID,
resource and protected/offered interval, with matching unique target keys.
Permit multiple released processing allocations in history, but enforce at
most one unreleased allocation per operation. Preserve the existing unique
offer/reservation allocation ownership. Extend deferred lifecycle checks on
both owners and allocations so changes to either side cannot bypass the rules.
Terminal reservations never retain their old allocation to protect a queue.

Cancellation/no-show processing locks the source reservation and old allocation,
then atomically updates lifecycle/release timestamps, releases that allocation,
inserts the unique workflow and inserts its protection. Flush the old release
before inserting replacement protection because the overlap constraint is
immediate. Failure rolls back the entire transaction. No remote request occurs
inside the release transaction; existing public cancellation behavior stays
unchanged. Duplicate transitions cannot create another initial workflow.

Subsequent processing locks operation, attempt, offer and allocation in that
order, skipping absent rows. Create/resume attempts and transfer/release holds
under the operation row lock. HTTP calls occur outside those transactions.
After any response, reacquire locks and verify operation state, current attempt,
offer binding and server time before applying it. A stale result cannot change
a closed workflow or superseded attempt. Concurrent workers reuse the persisted
attempt and identifiers; uniqueness and conditional state changes prevent two
offers. Cleanup never waits for an HTTP call to finish while holding these rows.

## Useful remaining time

Before creating protection, selecting again, saving an offer or making it ready,
recheck server time. At or after original start, fewer than 15 minutes remaining
closes unfinished processing as `INSUFFICIENT_TIME`; exactly 15 is permitted.
At or after original end use `INTERVAL_ENDED`. Release local protection in that
closure transaction, invalidating any unfinished offer. Run local time cleanup
before remote calls so outages cannot prevent it. Original queue identity never
changes. Subsequent claim time is checked again under SCRUM-88.

## Cap integration boundary

Offer processing receives an explicit `cap_checker(db, user_id, now) -> bool`,
with no eligible default. Production wires
`app.modules.reservations.offer_eligibility.has_offer_capacity`. It reads the
Reservation database using SCRUM-99's `COUNTED_RESERVATION_STATUSES` and
`MAXIMUM_ACCOUNT_RESERVATIONS`: count `CONFIRMED`/`ACTIVE` rows for the selected
account with `end_time > now`, across all resources and dates. A count below
two is eligible; two or more records a `CAP_REACHED` skip. Query failures
roll back the local step and leave the same selection retryable.

This read takes no account advisory lock, reserves no account place, and is
only an eligibility snapshot. Pending offers do not count. Production refuses
to run processing without an explicit checker; isolated tests may supply
controlled outcomes. SCRUM-99's `enforce_account_reservation_limit(db, user_id)`
remains exclusively the transactional guard for direct bookings and SCRUM-88
claims. Claims take that guard before offer/allocation locks and create the
reservation and transfer its allocation in that same transaction. Offer
creation does not promise that the recipient can still claim later.

## Offer states

| Stored status | Meaning | Capacity | Claimable state? |
| --- | --- | --- | --- |
| `AWAITING_ACK` | Recipient and offer saved locally; Waitlist acknowledgment is not yet confirmed locally. | Exactly one unreleased offer allocation. | No. |
| `PENDING` | Matching acknowledgment recorded and offer made ready locally. | Exactly one unreleased offer allocation. | Yes, subject to every claim guard below. |
| `CLAIMED` | Exactly one reservation was created from this offer. | Allocation ownership transferred to that reservation. | No new claim; replay the original successful claim for the same recipient. |
| `DECLINED` | Recipient declined a pending offer. | No unreleased allocation owned by this offer. | No. |
| `EXPIRED` | A pending offer reached its expiry. | No unreleased allocation owned by this offer. | No. |
| `INVALIDATED` | An unfinished offer cannot become ready, or reconciliation establishes that the offer is no longer valid. | No unreleased allocation owned by this offer. | No. |

Legal transitions are `AWAITING_ACK` to `PENDING` or `INVALIDATED`, and `PENDING`
to `CLAIMED`, `DECLINED`, `EXPIRED` or `INVALIDATED`. Repeated terminal actions
do not change the stored outcome. Invalidation reasons are `INTERVAL_ENDED`,
`INSUFFICIENT_TIME`, `WAITLIST_ENTRY_NOT_ACTIVE`, `OPERATION_CONFLICT`,
`ACCOUNT_INELIGIBLE`, `RESOURCE_INELIGIBLE`, or `CAP_REACHED`; use only a
confirmed result, never a dependency outage. Decline uses `RECIPIENT_DECLINED`
and expiry uses `TTL_ELAPSED`.

`AWAITING_ACK` is the initial state, never `PENDING`. Capacity protection
before a recipient is selected belongs to a queue-processing operation,
not an offer with a null recipient. Terminal states never return to
`AWAITING_ACK` or `PENDING`.

## Required offer values

| Value | Source and rule |
| --- | --- |
| `id` | Reservation database generated durable offer ID. |
| `selection_operation_id` | Persisted selection attempt UUID; reused for acknowledgment under SCRUM-86. One offer per selection attempt. |
| `waitlist_entry_id`, `user_id` | Validated selection result. Required from insertion. |
| `resource_id`, `queue_start`, `queue_end` | Original exact queue, matched against the validated selection result. Immutable. |
| `start_time`, `end_time` | Actual offered interval from the processing operation. Separate from original queue identity. |
| `status` | One of the states above. |
| `created_at` | Server time when the local offer is inserted. |
| `acknowledged_at` | Nullable; server time when the matching successful acknowledgment is recorded locally. This is not proof of current remote entry state. |
| `ready_at` | Nullable; server time of the atomic transition to `PENDING`. Set once and preserved. |
| `expires_at` | Null before readiness. On readiness, `min(ready_at + configured offer TTL, end_time)`. TTL defaults to five minutes. Preserve the stored result on retries. |
| `closed_at`, `close_reason` | Required for `DECLINED`, `EXPIRED`, `INVALIDATED`; null while awaiting acknowledgment or pending. Preserve terminal history. |
| `claimed_at` | Required for `CLAIMED`; claim time from SCRUM-88. |

Readiness timestamps and expiry remain stored after terminal transitions when
the offer was previously ready; invalidation before readiness leaves them null.
Set `acknowledged_at` only on a verified matching acknowledgment, even when
recorded later solely for reconciliation; that alone cannot set `ready_at`.
`claimed_at` is null for every other state; closure fields are null for `CLAIMED`.

Use local database constraints to enforce state/timestamp consistency, one
unreleased allocation for each capacity-holding offer, matching allocation
resource/interval, and no unreleased offer allocation for terminal offers.
Enforce at most one live offer per Waitlist entry across both `AWAITING_ACK`
and `PENDING`. Preserve the database overlap constraint and exactly one
allocation owner. Claim transfers and interval reconciliation are atomic.

## Readiness transition

1. Persist the offer and its capacity hold before calling acknowledgment.
2. Call acknowledgment with the persisted selection UUID, entry ID and offer ID.
3. After a matching successful response, lock and reread the local processing
   operation and offer. Never promote a terminal offer or closed operation.
4. Recheck server time and whether the interval remains useful under the
   approved remaining-time rule. An ended interval cannot become ready.
5. In one local transaction, record acknowledgment, change `AWAITING_ACK` to
   `PENDING`, set `ready_at` and `expires_at`, and finish offer-creation processing.

A lost response or crash retries the same acknowledgment identifiers. Only the
first successful local transition sets readiness and expiry. Late responses
cannot resurrect invalidated offers or generate readiness notifications.
SCRUM-86 acknowledgment replay records an earlier success, even if the student
has since left. Current leave/claim reconciliation remains a SCRUM-88/89
contract requirement; readiness never substitutes for those claim guards.

## SCRUM-88 claim guards

Only `PENDING` permits a new claim. Under the claim transaction's agreed locks,
verify the authenticated recipient, `server_now < expires_at`, an unreleased
matching offer allocation, current account/resource eligibility, shared cap,
and applicable queue-leave reconciliation. Recheck stored state after locking.

For a claim at or after original start, require at least 15 minutes remaining,
start the reservation at claim time and retain original end. Only rooms receive
a fresh check-in deadline. Exactly 15 minutes is allowed; less is rejected.
Before original start, retain the approved future offered interval.

`PENDING` is necessary, not sufficient. Repeated successful claims return the
original reservation to the authenticated recipient without another allocation.

## Recovery and expiry ownership

| Case | Required owner and behavior |
| --- | --- |
| Queue processing has no recipient and protected interval ends | SCRUM-87 closes the operation with `INTERVAL_ENDED` and releases protection atomically, without calling Waitlist. |
| `AWAITING_ACK` reaches offered end | SCRUM-87 invalidates the offer with `INTERVAL_ENDED`, closes processing and releases its hold atomically. |
| Acknowledgment confirms a domain conflict | SCRUM-87 reconciles the conflict. An invalidated offer loses its hold; any continued useful processing receives protection atomically, without a booking gap. |
| A required dependency is unavailable | SCRUM-87 preserves retryable work and protection while useful; failure alone never means an empty queue. |
| `PENDING` reaches `expires_at` | SCRUM-89 expires it and releases only its pending hold. It must never release an accepted reservation's allocation. |

Local interval-end cleanup runs independently of remote service success.
Outstanding remote reconciliation is stored separately from local terminal
status. Retain operation UUID, entry ID and offer ID after invalidation.
The exact remote closure operation for an already acknowledged entry remains
to be agreed in SCRUM-89; SCRUM-86 does not supply it. A closed local operation
must never falsely imply that remote reconciliation succeeded.

## Notification readiness boundary

SCRUM-95 consumes the first committed transition to `PENDING`, identified by
the durable offer ID and immutable `ready_at`. An `AWAITING_ACK` insert or a
remote acknowledgment alone must not generate a recipient offer notice.

The event's semantic identity is `(offer_id, OFFER_READY)`. The recipient and
content come from the stored offer: `user_id`, `resource_id`, actual offered
start/end, `expires_at`, and offer ID. Original queue times must not be displayed
as the actual offered interval when they differ.

The persisted readiness marker allows notification processing to recover after
crashes without depending on an in-memory callback. SCRUM-95 owns notification
storage/API/payload shape and enforces uniqueness by recipient/event/type.
Notification creation failures retry independently and never undo a valid
offer or booking. Repeated acknowledgment/worker runs produce at most one
offer-ready notice. Before creating a delayed notice, recheck that the offer is
still pending, unexpired and useful. Notification actions always use current
server claim guards; an old notice never authorizes a claim.

## Verification

Use real PostgreSQL for allocation and transaction checks, with an injected
server clock for time boundaries.

1. `AWAITING_ACK` holds capacity but cannot be claimed and creates no notice.
2. Successful acknowledgment commits `PENDING`, one readiness marker and a
   stored expiry. Retries preserve these values and create no duplicate notice.
3. Crash after remote acknowledgment but before local commit recovers using the
   same identifiers and creates only one local ready transition.
4. With Waitlist unavailable, recovery at exactly offered end releases a
   processing hold or invalidates an unfinished offer without a remote call.
   Restart and repeated passes do not recreate capacity or readiness.
5. A delayed acknowledgment after invalidation cannot change terminal state,
   renew a hold, or create a readiness event.
6. A pending claim at exactly expiry fails even before the expiry worker runs.
   A claim at exactly 15 remaining minutes is allowed subject to other guards;
   one below 15 minutes fails.
7. Claim versus expiry permits one winning transition and preserves an accepted
   reservation's allocation. Acknowledgment versus interval cleanup cannot
   produce a terminal offer with an unreleased hold.
8. Notification processing retries after failure, deduplicates readiness and
   suppresses a delayed actionable notice for a no-longer-useful offer.
9. Cancellation/no-show release and replacement protection commit together;
   competing bookings fail the overlap constraint, and injected insertion
   failure rolls back lifecycle changes and preserves the original allocation.
10. Concurrent/repeated release processing creates one workflow. Concurrent
    workers create one unfinished attempt and one offer per selection UUID.
11. Invalid owner combinations, mismatched intervals, live offers without
    holds and terminal owners with unreleased holds fail database checks.
12. A fresh attempt adds exclusions without mutating the earlier request;
    restart reuses its saved UUID and request. Test empty results separately
    from outages. Verify cleanup at exactly 15 minutes, just below 15 minutes,
    and at interval end, including stale HTTP responses after closure.

Offer eligibility tests exercise the real count-only reader and its status/time
boundaries. Transactional cap enforcement belongs to SCRUM-99 and the SCRUM-88
claim integration; controlled checker outcomes do not verify that enforcement.
