# SCRUM-86 — Internal Waitlist selection and acknowledgment

## API boundary

Use the endpoint paths, JSON shapes, service authentication, and client error
handling in [the SCRUM-98 contract](scrum-98-internal-service-contract.md#queue-integration-contract-for-scrum-86).
Protect both endpoints with `require_reservation_service` and `WaitlistRoute`.
Public join/list/leave remain student-only. IDs are decimal strings, operation
IDs are UUIDs, and offset-aware times are normalized to UTC. Reject invalid
requests before changing stored data.

## Selection

`POST /api/v1/internal/waitlists/select` selects the first `WAITING` entry in
the exact `(resourceId, desiredStart, desiredEnd)` queue, excluding
`excludedEntryIds`, ordered by `(created_at, id)`. Preserve the original queue
interval even when an eventual offer covers only the remaining time.

Save and return the candidate, or `entry: null` when no candidates remain for
that request. Selection does not change entry status or reserve capacity.
Reservation checks current account/resource eligibility and the shared cap.
To skip an ineligible candidate, it sends updated exclusions with a new
operation ID. Exclusion does not cancel an entry or change its join time.
An unavailable eligibility service is a retryable failure, not a reason to skip.

## Durable operation storage

Add one Waitlist-owned `waitlist_operations` table through Waitlist's migration
history in the existing shared `db`. It stores queue-operation metadata only;
offers and capacity protection remain in Reservation.

| Stored value | Rule |
| --- | --- |
| Operation type and UUID | Unique together: selection and acknowledgment have separate records. |
| Normalized request | Binds the ID to its original inputs, including exclusions. |
| Result and HTTP status | Records the candidate, empty result, acknowledgment, or domain conflict. |
| Entry/offer identifiers where applicable | Link the result to the selected entry and acknowledged offer. |
| Creation timestamp | Retained with operation history. |

Save the operation result in the same transaction as any queue-state change.
Concurrent identical requests must converge on one stored result. A retry after
a crash or lost response reuses that result; different inputs under the same
endpoint/ID return `409 OPERATION_CONFLICT`. Storage failures roll back and
return a retryable error, never an empty selection or successful acknowledgment.
Do not delete operation history during this release or add cross-service
foreign keys.

## Acknowledgment and leave

`POST /api/v1/internal/waitlists/acknowledge` must match a stored nonempty
selection under the same operation ID and entry ID. Missing/mismatched selection
returns `409 OPERATION_CONFLICT`. Reservation supplies its durable offer ID.

Lock the entry against concurrent acknowledgment/leave. If it is still
`WAITING`, atomically change it to `OFFERED` and save the acknowledgment. Two
operations cannot successfully bind the entry to different offers. A conflicting
binding returns `409 OPERATION_CONFLICT`; a cancelled or terminal entry returns
`409 WAITLIST_ENTRY_NOT_ACTIVE`. Never restore a cancelled entry.

A selection retry whose candidate has since left returns
`409 WAITLIST_ENTRY_NOT_ACTIVE`, rather than silently selecting someone else.
A candidate offered by another operation returns `409 OPERATION_CONFLICT`.
Successful acknowledgment retries return the recorded acknowledgment without
changing the entry again, even if it later leaves; that response records the
earlier acknowledgment, not current offer eligibility. An empty-selection retry
remains empty; checking again requires a new operation ID.

Reservation must reconcile its offer/hold after a conflict or later leave.
SCRUM-87 serializes processing for released capacity and owns eligibility,
holds, offer creation, and recovery. Selection alone does not prevent two
different operations from reading the same candidate. Claims and later
leave/claim reconciliation remain in SCRUM-88/89.

## Verification

Verify exact queues, FIFO ties, exclusions, UTC equivalence, and empty results;
service-only access and unchanged public access; stored retries across restart;
changed-request conflicts; concurrent selection/acknowledgment/leave; rollback
on storage failure; and preservation of entry IDs, join times, and history.
Concurrency and persistence checks use real PostgreSQL.
