# Resource Filter Behavior and Availability API

> Sprint 2 integration: [SCRUM-72 batch availability contract](scrum-72-batch-availability.md)
> defines Reservation-service allocation reads for both existing catalog paths.
> This document is the original Sprint 1 design; the SCRUM-72 contract identifies
> current validation rules that supersede its provisional assumptions.

## Purpose

Define how students filter Allocat resources by category, minimum capacity, features, and reservation time. This spec also defines validation rules for reservation time ranges, combined-filter behavior, and the API contract the React frontend will use to retrieve filtered resources and their availability.

This design supports the Sprint 1 resource search and filtering story: students need to find simulated rooms or equipment that match their needs and are available for a selected time period.

## Project Context

Allocat is a FastAPI modular-monolith application with a React and TypeScript frontend. The first sprint includes a virtual resource catalog, resource search/filtering, and basic reservations using simulated campus data. Resources may include study rooms, music practice rooms, meeting rooms, cameras, laptops, VR equipment, and other shared hardware.

Relevant project conventions from the current repository:

- Future feature routes should live under `/api/v1`.
- JSON fields use `camelCase`.
- HTTP errors use FastAPI's default `{"detail": ...}` shape until the team agrees on a final error contract.
- Resource and reservation behavior should prevent double-booking at the backend and database level, not only in the frontend.
- PostgreSQL range types and exclusion constraints are expected to prevent overlapping reservations for the same resource.

## Resource Model Assumptions

The availability API depends on these resource and reservation concepts. Exact table names can be finalized with the database schema owner.

### Resource

Each resource should expose:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | string | Yes | Stable resource identifier, preferably UUID. |
| `name` | string | Yes | Human-readable name, such as `Study Room A`. |
| `category` | string | Yes | Resource category slug, such as `study_room`, `music_room`, `camera`, `laptop`, or `vr_equipment`. |
| `capacity` | integer or null | No | Number of people supported. Equipment without meaningful capacity may use `null`. |
| `features` | string array | Yes | Feature slugs, such as `whiteboard`, `projector`, `quiet`, `wheelchair_accessible`, `hdmi`, or `tripod`. |
| `location` | string | Yes | Campus/building/location label shown in the catalog. |
| `status` | string | Yes | `active`, `maintenance`, or `retired`. Only `active` resources are reservable. |

### Reservation

Reservations used in availability checks should include:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | string | Yes | Stable reservation identifier. |
| `resourceId` | string | Yes | Resource being reserved. |
| `studentId` | string | Yes | User who owns the reservation. |
| `startTime` | ISO 8601 datetime | Yes | Reservation start time. |
| `endTime` | ISO 8601 datetime | Yes | Reservation end time. |
| `status` | string | Yes | Availability checks should block on `pending`, `confirmed`, and `checked_in`. They should ignore `cancelled`, `expired`, and `no_show`. |

## Filter Inputs

The React frontend should be able to send these query parameters to the availability endpoint.

| Query parameter | Type | Required | Example | Behavior |
| --- | --- | --- | --- | --- |
| `category` | string | No | `study_room` | Return resources in one category. |
| `minCapacity` | integer | No | `4` | Return resources with `capacity >= minCapacity`. |
| `features` | comma-separated string list | No | `whiteboard,projector` | Return resources that contain every requested feature. |
| `startTime` | ISO 8601 datetime | Required for availability filtering | `2026-10-05T14:00:00-05:00` | Start of requested reservation window. |
| `endTime` | ISO 8601 datetime | Required for availability filtering | `2026-10-05T15:30:00-05:00` | End of requested reservation window. |
| `availableOnly` | boolean | No, default `true` when time range is present | `true` | When `true`, only return resources available for the full requested time range. When `false`, return matching resources with `isAvailable` status. |
| `page` | integer | No, default `1` | `1` | One-based page number. |
| `pageSize` | integer | No, default `20`, max `100` | `20` | Number of resources returned per page. |

### Filter Input Rules

- `category` must match a known category slug.
- `minCapacity` must be a positive integer greater than or equal to `1`.
- `features` must be a comma-separated list of known feature slugs.
- Duplicate feature slugs should be ignored.
- Unknown feature slugs should return `422 Unprocessable Entity`.
- Empty filter values should be treated as invalid, not silently ignored.
- Filters should be case-sensitive and slug-based. The frontend can show user-friendly labels but should send slugs.
- Pagination should be applied after filtering and sorting.

## Time Range Validation

Availability filtering requires both `startTime` and `endTime`. The frontend may browse catalog resources without a time range by omitting both fields, but any availability-specific result must use a complete and valid time range.

### Valid Time Ranges

A time range is valid when all of the following are true:

- `startTime` and `endTime` are valid ISO 8601 datetimes.
- Both datetimes include an explicit timezone offset or use `Z`.
- `startTime` is before `endTime`.
- `startTime` is not in the past at request-processing time.
- The requested duration is at least 15 minutes.
- The requested duration is no more than 4 hours for rooms and no more than 24 hours for equipment, unless the reservation module later defines different limits.
- Both times align to 15-minute increments.

Examples of valid ranges:

```text
2026-10-05T14:00:00-05:00 to 2026-10-05T15:00:00-05:00
2026-10-05T19:30:00Z to 2026-10-05T21:00:00Z
```

### Invalid Time Ranges

The API should return `422 Unprocessable Entity` for invalid ranges:

| Invalid case | Example | Reason |
| --- | --- | --- |
| Missing `endTime` | `startTime=2026-10-05T14:00:00-05:00` | Availability requires a complete window. |
| Missing `startTime` | `endTime=2026-10-05T15:00:00-05:00` | Availability requires a complete window. |
| Start equals end | `14:00` to `14:00` | Zero-length reservation. |
| Start after end | `15:00` to `14:00` | Negative duration. |
| Past start time | Yesterday to tomorrow | Reservations cannot begin in the past. |
| Too short | `14:00` to `14:05` | Minimum duration is 15 minutes. |
| Too long | `14:00` to `20:30` for a room | Exceeds max allowed duration. |
| Missing timezone | `2026-10-05T14:00:00` | Ambiguous across users and backend. |
| Not on 15-minute boundary | `14:10` to `15:10` | Reservation slots use 15-minute increments. |

## Combined-Filter Behavior

Filters should be combined using AND semantics. A resource must satisfy every provided filter to appear in the response.

Examples:

- `category=study_room&minCapacity=4` returns only study rooms with capacity of at least 4.
- `features=whiteboard,projector` returns only resources that have both `whiteboard` and `projector`.
- `category=study_room&features=whiteboard&startTime=...&endTime=...` returns only active study rooms with a whiteboard that are available for the full requested time range.

### Capacity Behavior

- `minCapacity` applies only to resources with a numeric `capacity`.
- If `minCapacity` is provided, resources with `capacity = null` should be excluded.
- Equipment categories that do not use capacity should not be shown when a capacity filter is active unless the team later defines equipment-specific capacity semantics.

### Feature Behavior

- Requested features use all-match behavior.
- Resource feature order should not matter.
- The API response may include all resource features, not only matched features, so the frontend can render complete resource cards.

### Availability Behavior

A resource is available for a requested time range when:

- The resource status is `active`.
- No blocking reservation exists for the same `resourceId` where the stored reservation range overlaps the requested `[startTime, endTime)` range.
- Blocking reservation statuses are `pending`, `confirmed`, and `checked_in`.
- Non-blocking reservation statuses are `cancelled`, `expired`, and `no_show`.

The API should treat ranges as half-open intervals: `startTime` inclusive and `endTime` exclusive. This allows a reservation ending at `15:00` and another reservation starting at `15:00` without overlap.

When `availableOnly=true`, unavailable resources are omitted from the response.

When `availableOnly=false`, matching resources are returned with:

- `isAvailable: true` when no blocking overlap exists.
- `isAvailable: false` when a blocking overlap exists.
- `nextAvailableTime` when the backend can determine the next available 15-minute boundary.

## Sorting

Default sorting should be stable and predictable:

1. Available resources first when `availableOnly=false`.
2. Category ascending.
3. Capacity ascending, with `null` capacity after numeric capacity.
4. Name ascending.
5. `id` ascending as a final tie-breaker.

Future iterations may add explicit `sort` query parameters, but this API should start with one deterministic default.

## Availability API Contract

### Endpoint

```http
GET /api/v1/resources/availability
```

### Query Parameters

```http
GET /api/v1/resources/availability?category=study_room&minCapacity=4&features=whiteboard,projector&startTime=2026-10-05T14:00:00-05:00&endTime=2026-10-05T15:30:00-05:00&availableOnly=true&page=1&pageSize=20
```

### Success Response

Status: `200 OK`

```json
{
  "items": [
    {
      "id": "res_001",
      "name": "Study Room A",
      "category": "study_room",
      "capacity": 6,
      "features": ["whiteboard", "projector", "wheelchair_accessible"],
      "location": "Library 2nd Floor",
      "status": "active",
      "isAvailable": true,
      "nextAvailableTime": null
    }
  ],
  "filters": {
    "category": "study_room",
    "minCapacity": 4,
    "features": ["whiteboard", "projector"],
    "startTime": "2026-10-05T14:00:00-05:00",
    "endTime": "2026-10-05T15:30:00-05:00",
    "availableOnly": true
  },
  "pagination": {
    "page": 1,
    "pageSize": 20,
    "totalItems": 1,
    "totalPages": 1
  }
}
```

### Response Fields

| Field | Type | Notes |
| --- | --- | --- |
| `items` | array | Filtered resource results. |
| `items[].id` | string | Resource identifier. |
| `items[].name` | string | Display name. |
| `items[].category` | string | Resource category slug. |
| `items[].capacity` | integer or null | Capacity when applicable. |
| `items[].features` | string array | Full resource feature list. |
| `items[].location` | string | Display location. |
| `items[].status` | string | Resource status. |
| `items[].isAvailable` | boolean or null | `true`/`false` when a valid time range is provided; `null` when browsing without time filters. |
| `items[].nextAvailableTime` | ISO 8601 datetime or null | Optional next available time. May be `null` for available resources or when not calculated. |
| `filters` | object | Normalized filters applied by the API. |
| `pagination` | object | Paging metadata for the frontend. |

### Empty Success Response

If filters are valid but no resources match, return `200 OK` with an empty `items` array.

```json
{
  "items": [],
  "filters": {
    "category": "study_room",
    "minCapacity": 12,
    "features": ["projector"],
    "startTime": "2026-10-05T14:00:00-05:00",
    "endTime": "2026-10-05T15:30:00-05:00",
    "availableOnly": true
  },
  "pagination": {
    "page": 1,
    "pageSize": 20,
    "totalItems": 0,
    "totalPages": 0
  }
}
```

### Catalog Browsing Without Time

The same endpoint may support catalog-style browsing when both `startTime` and `endTime` are omitted.

```http
GET /api/v1/resources/availability?category=laptop&page=1&pageSize=20
```

In this mode:

- Category, capacity, and feature filters still apply.
- `isAvailable` should be `null` because no reservation window was requested.
- `availableOnly` should be ignored unless a valid time range is provided.

## Error Responses

Use FastAPI's default error shape until the team defines a project-wide error envelope.

### Invalid Query Parameter

Status: `422 Unprocessable Entity`

```json
{
  "detail": [
    {
      "loc": ["query", "minCapacity"],
      "msg": "Input should be greater than or equal to 1",
      "type": "greater_than_equal"
    }
  ]
}
```

### Unknown Category

Status: `422 Unprocessable Entity`

```json
{
  "detail": "Unknown resource category: studio_room"
}
```

### Invalid Time Range

Status: `422 Unprocessable Entity`

```json
{
  "detail": "startTime must be before endTime and both values must include a timezone"
}
```

## Frontend Expectations

The React frontend should:

- Send filter values as query parameters.
- Use category and feature slugs internally, while rendering user-friendly labels.
- Disable the availability search action until both `startTime` and `endTime` are present and locally valid.
- Still handle backend validation errors because frontend validation is only a usability layer.
- Treat `items: []` as a valid "no matching resources" result, not an error.
- Use `isAvailable` to enable or disable reservation actions.
- Preserve the returned `filters` object when displaying active filters so the UI reflects backend-normalized values.

## Backend Implementation Notes

- Place resource filtering code inside the resource/catalog module boundary.
- Place reservation overlap logic in a service shared with the reservation module, so the reservation creation endpoint and availability endpoint use the same rules.
- Normalize request datetimes to UTC for comparisons, while returning ISO 8601 strings to the frontend.
- Enforce no-overlap behavior with database constraints for reservation creation. The availability endpoint is advisory for search and must not be the only double-booking protection.
- Add tests for each filter independently, combined filters, valid/invalid time ranges, and boundary cases where one reservation ends exactly when another begins.

## Acceptance Criteria

- Students can filter resources by category, minimum capacity, features, and reservation time.
- Multiple filters combine using AND behavior.
- Invalid time ranges produce `422 Unprocessable Entity`.
- Availability checks exclude resources with overlapping blocking reservations.
- The API returns a frontend-ready response with `items`, normalized `filters`, and `pagination`.
- Empty result sets return `200 OK` with `items: []`.
- The spec follows existing project conventions for `/api/v1`, camelCase JSON, and FastAPI error responses.

## Open Questions

- Should max reservation duration differ by category, or should the reservation module own a single global limit?
- Should the first implementation calculate `nextAvailableTime`, or return `null` until scheduling logic matures?
- Should category and feature slugs be hard-coded seed values for Sprint 1, or stored in lookup tables managed by administrators later?
