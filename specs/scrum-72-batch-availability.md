# SCRUM-72: Batch availability contract

Status: implementation contract. This first slice defines the API and integration
behavior; the endpoint and catalog changes follow in later SCRUM-72 commits.

## Purpose and ownership

The backend owns resource information and catalog filters. The Reservation service
owns reservations and resource allocations. Both existing catalog paths must read
allocation availability through the Reservation-service API:

- `GET /api/v1/resources/availability`
- `GET /api/v1/resources`

The backend must stop using its own `resource_allocations` table for these reads.
Services do not query each other's database. Existing public catalog request and
response formats remain compatible with their frontend callers.

## Batch endpoint

The Reservation service exposes a read-only operation using POST so the resource
IDs fit in a bounded JSON body rather than an increasingly long query string:

```http
POST /api/v1/reservations/availability
Authorization: Bearer <existing-user-token>
Content-Type: application/json
```

```json
{
  "resourceIds": [101, 102],
  "startTime": "2026-10-26T14:00:00-05:00",
  "endTime": "2026-10-26T15:00:00-05:00"
}
```

| Field | Required input | Validation |
| --- | --- | --- |
| `resourceIds` | JSON array of 1 to 500 integers | Each ID is between 1 and 9223372036854775807. Reject booleans, floats, strings, and nulls. Apply the 500-entry limit before deduplicating. |
| `startTime` | ISO 8601 timestamp string with an explicit UTC offset or `Z` | Reject missing offsets, numeric timestamps, nulls, and invalid dates. |
| `endTime` | ISO 8601 timestamp string with an explicit UTC offset or `Z` | Same timestamp validation; must be strictly after `startTime` when compared as instants. |

All three fields are required. Reject unknown request fields. Deduplicate IDs in
first-occurrence order. The 500-entry limit bounds each request and database
lookup; callers split larger candidate sets into batches instead of truncating
the search. An empty candidate set needs no service call.

The batch API validates the interval's shape and ordering. Catalog-specific
booking eligibility remains at the backend catalog boundary: the existing search
validation still requires future starts within `RESERVATION_ADVANCE_DAYS`
(default 7), a duration from 15 minutes through
`RESERVATION_MAX_DURATION_MINUTES` (default 120), and 15-minute slot alignment.
The batch API does not repeat those clock-dependent checks after network travel.
It answers whether allocations overlap; it does not promise that a booking is
eligible. Booking creation continues to enforce its own current rules.

## Authentication and request flow

1. The backend authenticates the incoming catalog request as it does today.
2. For a time-filtered search with matching resources, it forwards that request's
   bearer token to the batch API. It does not send a client-supplied account ID.
3. The Reservation service reuses the SCRUM-71 token/account dependencies to call
   backend `GET /api/v1/users/me` and verify the account's current active status.
   Both existing roles, `student` and `administrator`, may read availability.
4. The Reservation service reads only its own allocation storage. This endpoint
   does not call resource list/detail APIs; the backend already owns the resource
   candidates. Its account callback must not trigger another availability call.

No JWT signing secret or additional service credential is copied into either
caller. Tokens and request authorization headers must not be logged.

## Success response

Return `200 OK` and `Cache-Control: no-store`:

```json
{
  "startTime": "2026-10-26T19:00:00Z",
  "endTime": "2026-10-26T20:00:00Z",
  "items": [
    {"resourceId": "101", "isAvailable": false},
    {"resourceId": "102", "isAvailable": true}
  ]
}
```

- Echo the requested interval normalized to UTC, serialized with `Z`.
- Return exactly one item per distinct requested ID, in first-occurrence order.
- `resourceId` is a canonical decimal string, matching existing response IDs:
  positive digits with no sign or leading zeros, within PostgreSQL bigint range.
- `isAvailable` is a JSON boolean, never null, a string, or an integer.
- The response contains no reservation IDs, owner IDs, tokens, or booking details.
- An ID without a blocking allocation returns `true`. This does not establish
  that the resource exists or is active; the backend checks those conditions.
- The endpoint has no category filters, sorting controls, result counts,
  pagination, or `nextAvailableTime` calculation. Those belong to the catalog.

The backend validates the entire response before using it: a JSON object, a
matching interval when compared as UTC instants, and exactly the requested unique
IDs with strict boolean values. Item order is not used to associate results;
match by ID. Reject missing, duplicate, unexpected, malformed, or out-of-range
IDs and invalid field types. Ignore additive response fields for compatibility.
An incomplete response is a dependency failure, not evidence of availability.

## Allocation rules

Use one set-based overlap query per nonempty batch, against the Reservation
service's `resource_allocations` table:

```text
resource_id is in the requested IDs
AND released_at IS NULL
AND start_time < requested_end
AND end_time > requested_start
```

Normalize request instants to UTC for comparison. These strict comparisons use
half-open intervals `[startTime, endTime)`: an allocation ending at the requested
start or beginning at the requested end does not block it.

Any unreleased overlapping allocation blocks availability, including an
offer-owned allocation. Do not substitute reservation status or an elapsed
check-in deadline for the allocation's release state. Cancellation and no-show
release make the slot available only after the release transaction commits.

Availability is advisory. Concurrent bookings may change it immediately after a
read, and separate batches do not form a single database snapshot. Booking's
PostgreSQL exclusion constraint remains the final protection against overlaps.
This endpoint does not write, reserve, release, or lock slots for the caller.

## Catalog integration and pagination

For either public catalog path:

1. Preserve existing authentication and query validation.
2. Select all active resources matching the non-time filters. Category, minimum
   capacity, and all requested features combine with AND behavior. Preserve the
   additional `equipmentType` filter supported by `/api/v1/resources`.
3. With a valid time window, request availability for every distinct candidate
   ID in batches of up to 500. For M candidates, this is `ceil(M / 500)` batch
   requests, plus each batch's account verification callback. Never make a
   separate availability or resource-detail request per resource.
4. Validate all batches before returning any results. If `availableOnly=true`,
   remove unavailable candidates. If false, keep them with their boolean flag.
5. Apply each endpoint's existing deterministic ordering, including available
   resources first for time-filtered searches, category, capacity with nulls last,
   name, and the existing ID tie-breaker.
6. Calculate `totalItems` and `totalPages` from the complete filtered result, then
   take the requested page. Do not request availability for only an already
   paginated subset, or paginate each batch separately.

When no time window is supplied, preserve `isAvailable: null` and normalized
`availableOnly: null`; do not contact the Reservation service. With no candidates,
return the existing empty success response and zero totals without a service
call. A valid page beyond the final page returns empty items with the correct
totals for the whole result set.

Preserve each endpoint's current `items`, `filters`, and `pagination` shapes and
field types. In particular, `/resources/availability` keeps lowercase inventory
status, while `/resources` keeps its richer resource fields and uppercase status.
Keep `nextAvailableTime: null`. Time-filtered successes and failures use
`Cache-Control: no-store` so previous availability is not reused as current data.

## Failure contract

The batch endpoint uses the existing Reservation-service structured error shape:

```json
{
  "detail": {
    "code": "AVAILABILITY_CHECK_UNAVAILABLE",
    "message": "Availability could not be checked. Please try again.",
    "fieldErrors": [],
    "retryable": true
  }
}
```

| Situation | Batch endpoint behavior | Backend catalog behavior |
| --- | --- | --- |
| Missing or malformed bearer credentials | Existing `401 AUTHENTICATION_REQUIRED` or `401 INVALID_TOKEN`; `WWW-Authenticate: Bearer`. | Preserve existing catalog authentication errors; a batch `401` becomes a catalog `401` asking the user to sign in again. |
| Backend confirms invalid/expired token or inactive account | Existing `401 INVALID_OR_INACTIVE_ACCOUNT`; `WWW-Authenticate: Bearer`. | Return `401`; no results. |
| Account check times out, fails, or returns unusable data | Existing retryable `503 ACCOUNT_CHECK_UNAVAILABLE`; `Retry-After: 5`. | Return retryable `503 AVAILABILITY_CHECK_UNAVAILABLE`. |
| Invalid batch body or interval | `422 VALIDATION_ERROR`, with `fieldErrors` using the existing route error envelope. | Catalog query errors keep their existing `422` formats; a `422` from the batch API after local validation is a dependency/contract failure and becomes `503`. |
| Known allocation database unavailability | Retryable `503 AVAILABILITY_CHECK_UNAVAILABLE`; `Retry-After: 5`. | Return the same availability-unavailable contract. |
| Connection failure, timeout, redirect, unexpected HTTP status, invalid JSON, incomplete result, or mismatched interval | A transport failure may have no HTTP response; unexpected service errors may return `500`. | Return retryable `503 AVAILABILITY_CHECK_UNAVAILABLE`; `Retry-After: 5`. Do not follow redirects. |

All batch HTTP responses, including errors, use `Cache-Control: no-store`.
Catalog availability-dependency errors use the structured example above and
`Cache-Control: no-store`. Never return partial batches, silently omit failed
resources, fall back to the backend allocation table, or treat failure as an empty
set of blocked IDs. Even `availableOnly=false` requires a successful check.

The backend client uses `RESERVATION_API_URL` (service origin without `/api/v1`;
standalone default `http://localhost:8002`) and
`RESERVATION_TIMEOUT_SECONDS` (per HTTP operation, default 2; greater than zero
and at most 30). Reuse one HTTP client for the incoming catalog request and close
it afterward. Do not automatically retry or replay requests; callers may retry
after the reported failure. Root Compose wiring follows in SCRUM-73.

## Acceptance checks for subsequent slices

- Reject invalid IDs, malformed bodies, missing offsets, and reversed/equal
  intervals; accept equivalent offsets and deduplicate valid IDs.
- Allow active students and administrators, reject invalid/inactive accounts,
  and report failed account verification without reading allocations.
- Cover partial, enclosing, and exact overlaps; both adjacency boundaries;
  released allocations; multiple resources; and unreleased offer allocations.
- Check batches of 1 and 500, reject 501 entries, and cover a catalog with more
  than 500 matching candidates. Verify batching rather than per-resource calls.
- Cover both catalog paths, combined filters, both `availableOnly` values,
  deterministic ordering, empty results, no-time browsing, and out-of-range pages.
- Put booked resources among the first candidates and verify later available
  resources fill the first page, with correct totals across batch boundaries.
- Reject incomplete/malformed responses and failed later batches without
  returning partial results or stale/default availability.
- In isolated real-service tests, create a booking and verify both catalog paths
  see it; cancel/release it and verify availability returns. Check outages and
  adjacent slots using separate backend and Reservation-service databases.

## Scope and related contracts

This contract supersedes the original filter design only for allocation ownership
and service communication. For current search validation, the existing catalog
implementation and [reservation rules](reservation-rules.md) take precedence over
the original design's provisional per-category duration limits and status list.

- [Original public filtering contract](resource-filter-behavior-and-availability-api.md)
- [Reservation-service setup and existing verification](../reservation-service/README.md)
- SCRUM-73: application startup, service health endpoints, and frontend routing.
- SCRUM-74: final extraction verification, preservation of existing bookings, and
  startup/cutover documentation. This contract does not migrate existing data.
