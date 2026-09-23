# Reservation Rules and API Contract

Sprint 1, story 5 (SCRUM-23). Scope: creating reservations only. Table structures and the overlap constraint live in `database-schema.md`; this file defines the booking rules and the API every caller follows.

## Booking rules

- Only authenticated users with role `student` can book. The owner comes from the JWT (the signed login token), never from the request body.
- Duration: minimum 15 minutes. Maximum comes from the resource's policy `resource_policies.max_duration_minutes`; when no policy exists, the global default of 120 minutes applies.
- The start time may not be in the past, and may not be more than 7 days ahead (config `RESERVATION_ADVANCE_DAYS`).
- A resource is bookable only when `resources.status` is `ACTIVE`.
- Both timestamps are sent in ISO 8601 with a UTC offset and stored as `timestamptz`. Every interval is a half-open range `[start, end)`: a booking ending at 3:00 PM and one starting at 3:00 PM do not overlap.
- Creating a booking inserts the `reservations` row (status `CONFIRMED`) and its `resource_allocations` row in one transaction. The allocation is what the database protects from double booking.

## Status vocabulary

Sprint 1 writes only `CONFIRMED`. Reserved for later sprints (already allowed by the schema): `AWAITING_CHECKIN`, `ACTIVE`, `COMPLETED`, `CANCELLED`, `NO_SHOW`, `EXPIRED`.

## API

| Endpoint | Method | Request body | Success | Auth | Errors |
|---|---|---|---|---|---|
| `/reservations` | POST | `resource_id` (int), `start_time` (ISO 8601), `end_time` (ISO 8601) | 201 + the created reservation (`id`, `user_id`, `resource_id`, `start_time`, `end_time`, `status`, `created_at`) | bearer, role `student` | 401, 403, 404 `resource_not_found`, 409 `resource_unavailable`, 409 `reservation_conflict`, 422 `invalid_time_range`, `duration_out_of_range`, `outside_booking_window` |

All errors use the shared envelope: `{ "error": { "code": "...", "message": "...", "details": {} } }`.

For 409 `reservation_conflict`, `details` carries `conflicting_start` and `conflicting_end` of the blocking booking so the form can show which slot was taken.

## Validation order

A request that fails several checks always returns the same error. First failure wins:

1. Authenticated and role `student` (401 `unauthenticated`, 403 `forbidden`)
2. Resource exists (404 `resource_not_found`)
3. Resource bookable: `status = 'ACTIVE'` (409 `resource_unavailable`)
4. `invalid_time_range` (422): `end_time <= start_time`, missing UTC offset, or `start_time` in the past
5. `duration_out_of_range` (422): below the minimum or above the policy maximum
6. `outside_booking_window` (422): start more than 7 days ahead
7. Overlap (409 `reservation_conflict`)

## Conflict behavior

- The service first runs an availability query (open allocations for the same resource overlapping the requested range) so the user gets a friendly, immediate 409.
- The database is the final authority: the exclusion constraint `ex_resource_allocations_no_overlap` on `resource_allocations` rejects any overlapping unreleased allocation. Two simultaneous requests for the same slot produce exactly one 201 and one 409, never two bookings.
- If the pre-check says free but the constraint fires (a lost race), the API catches the constraint error by name, fetches the blocking booking, and returns the same 409 shape. In the rare case the winner released in between, `details` may be empty; the code is still 409.

## Acceptance criteria

- AC-1: A valid request creates a confirmed reservation owned by the authenticated student.
- AC-2: Invalid time ranges, past start times, and unusable resources are rejected.
- AC-3: Concurrent overlapping requests for the same resource produce exactly one success and one conflict.
- AC-4: Adjacent reservations and simultaneous reservations for different resources are allowed.
- AC-5: Durations below 15 minutes or above the policy maximum are rejected with 422 `duration_out_of_range`.
- AC-6: Starts more than 7 days ahead are rejected with 422 `outside_booking_window`.
- AC-7: Overlaps return 409 `reservation_conflict`; non-`ACTIVE` resources return 409 `resource_unavailable`; unknown resources return 404 `resource_not_found`.
- AC-8: Only students can create; ownership always comes from the JWT.
