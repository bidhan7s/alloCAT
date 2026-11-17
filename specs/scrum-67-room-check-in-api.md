# SCRUM-67: Room check-in API contract

Status: draft implementation contract, October 26, 2026. Jira requirements and
explicit team/delegated policy decisions are recorded separately below.

## Sources and scope

- [SCRUM-67](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-67)
- [SCRUM-44 acceptance criteria](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-44)
- [Permissions matrix](permissions-matrix.md)
- [Existing service conventions](../reservation-service/README.md)

The backend owns accounts and resources; the Reservation service owns
reservations, allocations, and check-ins. Use backend APIs, not cross-service
SQL. This contract covers the endpoint on service-owned reservations only.
Scanner UI, routing, deployment, data migration/cutover (SCRUM-73/74), and new
cancellation or room-closure workflows are outside SCRUM-67.

## Required behavior

### Authentication and identity

Use Reservation-service `get_current_account`, which verifies the bearer token
and current active account through backend `GET /api/v1/users/me`. Both students
and administrators may check in to their own reservations under identical rules;
`require_student` would incorrectly exclude administrators. No owner override
is allowed. Authentication, ownership, and matching QR validation apply to every
scan, including repeats and scans during resource API outages.

### First scan: no successful check-in record

Jira requires an owned, `CONFIRMED` room reservation, the matching room QR, and
`start_time <= server_now < checkin_deadline`. Equipment is excluded. Use the
stored start-plus-15-minute deadline, not a recomputed value.

SCRUM-95 room reminders become eligible at booking start and strictly before
the stored check-in deadline. Require a confirmed booking with an unreleased
allocation and no successful check-in; equipment has no room deadline.
Reminder creation uses the same reservation lock as check-in and no-show
processing. Stored reminders remain in history but are hidden by notification
list/read operations once the booking is no longer eligible.

The chosen check-in policy additionally requires a live resource API response
confirming kind `ROOM` and status `ACTIVE`. Reject disabled, maintenance,
retired, or deleted resources. These are explicit check-in decisions, not rules
inherited from booking. If resource verification fails, return retryable `503`
without changes; an explicit credential rejection remains `401`.

Sample server UTC time after acquiring the reservation lock and completing
required checks, immediately before evaluating the window. Arrival/client time
cannot preserve eligibility across a lock wait or dependency delay. Never
extend, pause, or modify the stored deadline because of outages or retries.

Atomically insert `CheckIn` with the accepted server timestamp and `method='QR'`
and set the reservation to `ACTIVE`. Retain its existing allocation. Return
success only after commit; failures roll back without changing stored state.

### Repeat: successful check-in record exists

After authenticating, locking the owned reservation, and validating its QR,
read the stored check-in before applying first-scan state, resource, or time
checks. A valid repeat returns the **original timestamp and current reservation
status**, without changing state or calling the resource API.

This applies after the deadline, during resource API outages, after catalog
disablement/maintenance/retirement/deletion, and in reservation states `ACTIVE`,
`COMPLETED`, or `EXPIRED`. It acknowledges history; it grants no new occupancy
permission, reactivation, or allocation claim. Account verification remains
mandatory even when the resource API is unavailable.

A trusted successful `CheckIn` establishes prior room eligibility. All production
writers must validate first-scan eligibility and atomically record success; the
reservation's resource association must remain unchanged afterward. Database
foreign-key, uniqueness, and QR-method constraints alone do not prove prior
eligibility. Status `ACTIVE`, a deadline, or a client flag alone cannot identify
a repeat. A check-in paired with a state other than `ACTIVE`, `COMPLETED`, or
`EXPIRED` is inconsistent: return generic `500`, without repair or mutation.

### Transaction and no-show coordination

1. Authenticate and validate request shape.
2. Lock and reload the caller-owned reservation with `SELECT ... FOR UPDATE`.
3. Validate the QR against its stored `resource_id`; then read its `CheckIn`.
4. If a record exists, apply the repeat rules and return its original timestamp.
5. Otherwise require `CONFIRMED`, then fetch and validate live resource metadata
   and reject non-`ROOM` resources. For a room, require the stored deadline,
   lock and verify its unreleased allocation, then require resource status
   `ACTIVE`. Sample server time after these checks and enforce the first-scan
   window. Equipment is rejected before room-specific deadline/allocation checks.
6. Insert the check-in and set `ACTIVE` together; commit before success.

Reuse the existing check-in table and reservation-before-allocation lock order.
Concurrent scans must re-read committed state under the reservation lock. The
existing no-show transition uses that same lock and rechecks `CONFIRMED`, deadline,
and absence of a check-in before releasing the allocation. A committed timely
check-in prevents no-show release; committed no-show prevents first check-in.
At the exact deadline a first scan fails, even if the worker has not run.

## Request and success response

Use existing bearer authentication, action routes, camelCase JSON, string response
IDs, structured errors, and `Cache-Control: no-store` on all responses.

```http
POST /api/v1/reservations/42/check-in
Authorization: Bearer <access-token>
Content-Type: application/json
```

```json
{ "qrPayload": "room:123" }
```

The route is `/api/v1/reservations/{reservationId}/check-in`. Require a positive
path ID within PostgreSQL bigint range (1–9223372036854775807). Require a string
`qrPayload` of at most 24 characters and reject unknown body fields. Reuse
`parse_room_qr_payload(payload)` to validate canonical `room:<positive bigint>`
text with no leading zeros, whitespace, sign, or suffix, then explicitly compare
the parsed ID with `reservation.resource_id`. Parsing failures are malformed QR
errors; a valid but different ID is a wrong-room error, without matching exception
messages. The expected room comes from the reservation. No client user ID, timestamp,
status, or repeat flag is accepted. Simulated QR codes identify rooms; they are
not signed credentials.

For a room reservation starting at `15:00Z`, with stored deadline `15:15Z`, a
first success at `15:04Z` returns `200 OK`:

```json
{
  "id": "42",
  "status": "ACTIVE",
  "checkedInAt": "2026-10-26T15:04:00Z"
}
```

A valid repeat at `15:20Z` returns the same body if the reservation is still
`ACTIVE`. After completion it returns `200 OK` with:

```json
{
  "id": "42",
  "status": "COMPLETED",
  "checkedInAt": "2026-10-26T15:04:00Z"
}
```

`id` is the reservation ID; `status` is current reservation state, not current
resource availability. Serialize the original timestamp in UTC with `Z`,
preserving precision. Both success paths have the same shape and no repeat flag.

## Errors

Use the existing envelope, with `fieldErrors: []` for non-field errors:

```json
{
  "detail": {
    "code": "CHECKIN_WINDOW_CLOSED",
    "message": "The check-in window has closed.",
    "fieldErrors": []
  }
}
```

| Condition | HTTP / code | Message or handling |
| --- | --- | --- |
| Missing/malformed bearer | `401 AUTHENTICATION_REQUIRED` / `INVALID_TOKEN` | Reuse existing auth behavior and `WWW-Authenticate: Bearer`. |
| Invalid/expired token or inactive account | `401 INVALID_OR_INACTIVE_ACCOUNT` | Reuse existing adapter behavior and bearer challenge. |
| Account verification unavailable | `503 ACCOUNT_CHECK_UNAVAILABLE` | Existing retryable error; applies to first and repeat scans. |
| Invalid body shape/type or path ID | `422 VALIDATION_ERROR` | Existing field errors. |
| Malformed QR string | `422 INVALID_ROOM_QR` | "Scan a valid room QR code." |
| Missing reservation or different owner | `404 RESERVATION_NOT_FOUND` | "That reservation could not be found." |
| QR identifies another room | `409 ROOM_QR_MISMATCH` | "This QR code identifies a different room." |
| First scan: equipment | `409 RESOURCE_NOT_ROOM` | "Only room reservations support QR check-in." |
| First scan: disabled room | `409 ROOM_DISABLED` | "This room is disabled and cannot be checked in to." |
| First scan: maintenance/retired room | `409 ROOM_UNAVAILABLE` | "This room is not available for check-in." |
| First scan: confirmed missing resource | `404 RESOURCE_NOT_FOUND` | "That resource does not exist." |
| First scan: failed/unusable resource verification | `503 RESOURCE_SERVICE_UNAVAILABLE` | "Resource information is unavailable. Please try again." |
| First scan: status not `CONFIRMED` | `409 RESERVATION_NOT_CHECKIN_ELIGIBLE` | "This reservation is not eligible for check-in." |
| First scan: before start | `409 CHECKIN_NOT_STARTED` | "The check-in window has not started." |
| First scan: at/after deadline | `409 CHECKIN_WINDOW_CLOSED` | "The check-in window has closed." |
| First scan: missing deadline/broken allocation invariant; or inconsistent repeat state | `500 INTERNAL_ERROR` | "Something went wrong. Please try again." No repair. |

Both `503` errors include `detail.retryable: true` and `Retry-After: 5`. Reuse the
resource adapter's explicit `401` handling. Only its recognized missing-resource
response establishes deletion; unexpected/malformed responses become `503`.
A valid repeat has no resource lookup or resource-status failure. Rejections
leave check-in, reservation, allocation, and deadline storage unchanged. The
transaction sequence defines precedence when multiple conditions fail: after
ownership/QR and repeat handling, first scans check `CONFIRMED`, resource lookup
and metadata validity, room kind, room deadline/allocation invariants, resource
status, then time eligibility. In particular, equipment returns
`409 RESOURCE_NOT_ROOM` despite its normal null room deadline; a room with a
missing deadline still returns `500 INTERNAL_ERROR`.

## Policy rationale

The team confirmed disabled-room rejection and outage-tolerant repeats. The task
owner confirmed unchanged deadlines and post-lock/post-check timing, and delegated
the remaining policies recorded here on October 26, 2026.

- First scans establish new occupancy, so current `ROOM`/`ACTIVE` verification is
  required. Maintenance, retirement, deletion, or unverifiable resource data
  cannot establish that eligibility.
- Repeats acknowledge an already validated event. Later catalog changes and
  completion/expiration do not erase it or justify rewriting its timestamp.
- Keeping current reservation status in the response avoids implying reactivation.
  No closure, cancellation, or allocation-release behavior is added to this API.
- A fixed deadline and a fresh post-check clock decision keep check-in and
  no-show processing consistent despite delays.

## Implementation acceptance checks

- Student/admin ownership and QR validation on both paths; failed account
  verification still blocks repeats during resource outages.
- First-scan `ROOM`/`ACTIVE` verification, every resource error above, and no
  storage changes or deadline extension on rejection.
- Start/deadline boundaries, delayed locks/checks, atomic success/rollback,
  concurrent scans, and both outcomes of check-in/no-show races in PostgreSQL.
- Original timestamp/current status on repeats before/after deadline, in
  `ACTIVE`/`COMPLETED`/`EXPIRED`, and after catalog changes or resource outages;
  assert no resource API calls and no writes. Reject inconsistent paired states.
- `ACTIVE` without a check-in must not qualify as a repeat. Existing direct-SQL
  race fixtures do not establish endpoint eligibility at the exact deadline.
- Request validation, response shape, errors, retry headers, and no-store headers.

No implementation, schema migration, routing change, or cutover is part of this
spec update.
