# SCRUM-82 — Waitlist join, personal list, and leave

This implements the current Jira ticket on top of SCRUM-80 authentication and
SCRUM-81 storage. The ticket requires an active **student**; its student-only
rule supersedes the older permissions proposal allowing administrators to join.

## Endpoints

All requests require the existing `Authorization: Bearer <token>` header.
Responses use `Cache-Control: no-store`, camelCase keys, and decimal-string IDs.

| Method and path | Success | Behavior |
| --- | --- | --- |
| `POST /api/v1/waitlists` | `201` entry | Join an exact resource/interval queue. |
| `GET /api/v1/waitlists` | `200 {"items": [...]}` | Only the current student's `WAITING` and `OFFERED` entries, with current positions, ordered by join time and ID. |
| `DELETE /api/v1/waitlists/{id}` | `200` cancelled entry | Cancel an owned active entry while keeping stored history. Repeated cancellation returns the same outcome. |

Join body:

```json
{
  "resourceId": 11,
  "desiredStart": "2026-10-28T14:00:00-05:00",
  "desiredEnd": "2026-10-28T15:00:00-05:00"
}
```

`resourceId` must be a positive JSON integer within PostgreSQL bigint range;
booleans, floats, and strings are rejected. Both times must be ISO timestamp
strings with UTC offsets. Unknown fields, including owner, status, and position,
are rejected. A successful entry has this shape:

```json
{
  "id": "42",
  "resourceId": "11",
  "desiredStart": "2026-10-28T19:00:00Z",
  "desiredEnd": "2026-10-28T20:00:00Z",
  "status": "WAITING",
  "createdAt": "2026-10-26T20:00:00Z",
  "position": 2
}
```

Positions are one-based ranks of all active entries in the exact
`(resource_id, desired_start, desired_end)` queue, ordered by `(created_at, id)`.
Ranking happens before the owner filter; other students' entries are never
returned. Equivalent timezone offsets identify the same interval. Cancellation
removes an entry from active ranks; subsequent reads reflect the new positions.
The cancellation response has `status: "CANCELLED"` and `position: null`.

## Validation and service boundaries

Before writing, join performs these reads with the incoming token:

1. Backend `GET /api/v1/users/me` verifies the active account and student role.
2. Backend `GET /api/v1/resources/{id}` verifies existence, matching identity,
   supported kind (`ROOM` or `EQUIPMENT`), and `ACTIVE` inventory status.
3. Reservation `GET /api/v1/reservations/booking-rules` exposes its actual booking
   configuration: `minimumDurationMinutes`, `maximumDurationMinutes`, and
   `advanceDays`. Waitlist checks a future ordered interval against these limits.
   This authenticated read-only addition uses booking's existing settings and
   minimum-duration constant; no duplicate policy configuration is introduced.
   Defaults remain 15–120 minutes and 7 days.
4. Reservation `POST /api/v1/reservations/availability` checks that the interval
   is blocked. The response must match the resource and interval and contain
   exactly one strict boolean availability value. Available intervals cannot
   be waitlisted.

The existing batch endpoint checks overlaps, not booking eligibility, so it
cannot replace the policy read. No slot-alignment rule is added: booking creation
itself does not require 15-minute alignment.

Only Waitlist storage is queried or changed locally. Joining inserts no booking,
allocation, or hold. Availability may change after its read; joining provides no
capacity guarantee. Concurrent duplicate protection remains the SCRUM-81 partial
unique index. Cancellation locks and updates only an owned entry. Missing and
other-owner entries both return `404 WAITLIST_ENTRY_NOT_FOUND`; claimed/expired
entries cannot be cancelled.

## Errors

Errors use `{"detail": {"code": "...", "message": "...", "fieldErrors": []}}`.

| Status | Codes / meaning |
| --- | --- |
| `401` | Missing, invalid, expired, or inactive-account token; includes a bearer challenge. |
| `403` | `STUDENT_ROLE_REQUIRED`. |
| `404` | `RESOURCE_NOT_FOUND`, `WAITLIST_ENTRY_NOT_FOUND`. |
| `409` | `RESOURCE_UNAVAILABLE`, `RESOURCE_ALREADY_AVAILABLE`, `WAITLIST_ENTRY_EXISTS`, `WAITLIST_ENTRY_NOT_ACTIVE`. |
| `422` | `VALIDATION_ERROR`, `INVALID_TIME_RANGE`, `DURATION_OUT_OF_RANGE`, `OUTSIDE_BOOKING_WINDOW`. |
| `503` | Account, resource, policy, availability, or Waitlist-storage unavailability; `retryable: true` and `Retry-After: 5`. |

Timeouts, redirects, unexpected responses, and malformed dependency data fail
without inserting an entry. No fallback to backend allocations or cached policy
defaults is used. List and leave need only the account API and Waitlist database.

## Configuration and verification

Native Waitlist configuration adds `WAITLIST_RESERVATION_API_URL` (origin only,
default `http://localhost:8002`) and `WAITLIST_RESERVATION_TIMEOUT_SECONDS`
(default 2, greater than zero and at most 30). Restart services after changes.
The existing backend origin/timeout settings are retained.

Start the Reservation HTTP service using its [setup instructions](../reservation-service/README.md)
and apply the existing Waitlist migration as described in [SCRUM-81](scrum-81-waitlist-storage.md).
Root Compose forwards the new settings to Waitlist; its default Reservation
origin is `http://host.docker.internal:8002`, for the documented standalone
Reservation process on the host. Override it with the actual reachable service
origin when using another network layout. The root Reservation worker is not
an HTTP server. Full application startup/cutover remains SCRUM-73/74 work.

From `waitlist/`, with its pinned dependencies installed:

```powershell
python -m ruff check .
python -m pytest -q
```

Set `MIGRATION_TEST_DATABASE_URL` to include isolated-schema PostgreSQL storage,
ownership, ranking, history, duplicate-race, and concurrent-leave checks. Without
it those tests skip. HTTP validation tests use simulated dependency responses;
they do not establish live cross-service connectivity. The separate Reservation
suite includes the authenticated booking-rules endpoint check.

Frontend controls/position displays (SCRUM-83), offers, allocation workers,
notifications, and full application cutover are outside SCRUM-82. No database
schema or existing migration changes are required.
