# Reservation Rules and API Contract

Sprint 1, story 5 (SCRUM-23). Scope: creating reservations only. Table structures and the overlap constraint live in `database-schema.md`; this file defines the booking rules and the API every caller follows.

## Booking rules

- Only authenticated users with role `student` or `administrator` can book; administrators book for their own account under the same rules (permissions matrix). The owner comes from the JWT (the signed login token), never from the request body.
- Duration: minimum 15 minutes, maximum from the global `RESERVATION_MAX_DURATION_MINUTES` config (default 120 minutes), applied to every resource. Per-resource overrides are deferred to a later sprint; there is no `resource_policies` table yet.
- The start time may not be in the past, and may not be more than 7 days ahead (config `RESERVATION_ADVANCE_DAYS`).
- A resource is bookable only when `resources.status` is `ACTIVE`.
- Both timestamps are sent in ISO 8601 with a UTC offset and stored as `timestamptz`. Every interval is a half-open range `[start, end)`: a booking ending at 3:00 PM and one starting at 3:00 PM do not overlap.
- Creating a booking inserts the `reservations` row (status `CONFIRMED`) and its `resource_allocations` row in one transaction. The allocation is what the database protects from double booking.

## Status vocabulary

Sprint 1 writes only `CONFIRMED`. Reserved for later sprints (already allowed by the schema): `AWAITING_CHECKIN`, `ACTIVE`, `COMPLETED`, `CANCELLED`, `NO_SHOW`, `EXPIRED`.

## API

| Endpoint | Method | Request body | Success | Auth | Errors |
|---|---|---|---|---|---|
| `/reservations` | POST | `resourceId` (int), `startTime` (ISO 8601), `endTime` (ISO 8601) | 201 + the created reservation (`id`, `userId`, `resourceId`, `startTime`, `endTime`, `status`, `createdAt`) | bearer, role `student` or `administrator` | 401, 403 `FORBIDDEN`, 404 `RESOURCE_NOT_FOUND`, 409 `RESOURCE_UNAVAILABLE`, 409 `RESERVATION_CONFLICT`, 422 `INVALID_TIME_RANGE`, `DURATION_OUT_OF_RANGE`, `OUTSIDE_BOOKING_WINDOW` |

All errors use the shared auth envelope (`specs/authentication-design.md`): `{ "detail": { "code": "...", "message": "...", "fieldErrors": [{}] } }`. JSON field names are camelCase.

Input contract (violations return 422 `VALIDATION_ERROR`): `resourceId` is a JSON integer from 1 to 9223372036854775807 — booleans, floats, and strings are rejected; `startTime` and `endTime` are ISO 8601 strings — numbers are rejected.

For 409 `RESERVATION_CONFLICT`, the `detail` object also carries `details` with `conflictingStart` and `conflictingEnd` of the blocking booking so the form can show which slot was taken; `fieldErrors` stays `[]`.

## Validation order

A request that fails several checks always returns the same error. First failure wins:

1. Authenticated and role allowed (401 `AUTHENTICATION_REQUIRED` / `INVALID_TOKEN` / `TOKEN_EXPIRED` per the auth contract, 403 `FORBIDDEN`)
2. Resource exists (404 `RESOURCE_NOT_FOUND`)
3. Resource bookable: `status = 'ACTIVE'` (409 `RESOURCE_UNAVAILABLE`)
4. `INVALID_TIME_RANGE` (422): `endTime <= startTime`, missing UTC offset, or `startTime` in the past
5. `DURATION_OUT_OF_RANGE` (422): below the 15-minute minimum or above the configured maximum
6. `OUTSIDE_BOOKING_WINDOW` (422): start more than 7 days ahead
7. Overlap (409 `RESERVATION_CONFLICT`)

## Conflict behavior

- The service first runs an availability query (open allocations for the same resource overlapping the requested range) so the user gets a friendly, immediate 409.
- The database is the final authority: the exclusion constraint `ex_resource_allocations_no_overlap` on `resource_allocations` rejects any overlapping unreleased allocation. Two simultaneous requests for the same slot produce exactly one 201 and one 409, never two bookings.
- If the pre-check says free but the constraint fires (a lost race), the API catches the constraint error by name, fetches the blocking booking, and returns the same 409 shape. In the rare case the winner released in between, `details` may be `{}`; the code is still 409.

## Acceptance criteria

- AC-1: A valid request creates a confirmed reservation owned by the authenticated user.
- AC-2: Invalid time ranges, past start times, and unusable resources are rejected.
- AC-3: Concurrent overlapping requests for the same resource produce exactly one success and one conflict.
- AC-4: Adjacent reservations and simultaneous reservations for different resources are allowed.
- AC-5: Durations below 15 minutes or above the configured maximum (default 120 minutes) are rejected with 422 `DURATION_OUT_OF_RANGE`.
- AC-6: Starts more than 7 days ahead are rejected with 422 `OUTSIDE_BOOKING_WINDOW`.
- AC-7: Overlaps return 409 `RESERVATION_CONFLICT`; non-`ACTIVE` resources return 409 `RESOURCE_UNAVAILABLE`; unknown resources return 404 `RESOURCE_NOT_FOUND`.
- AC-8: Only students and administrators can create; ownership always comes from the JWT.
