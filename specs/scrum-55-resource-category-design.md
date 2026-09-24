# SCRUM-55: Resource and Category Design

> Historical proposal: the implemented database contract now follows the primary
> schema in `docs/database-schema (3).md`. See
> [SCRUM-56 implementation notes](scrum-56-resource-migrations.md) for the current
> resource fields and migration limitations. The proposal below is retained for context.

**Jira:** [SCRUM-55 — Design resource/category schemas, catalog cards, and detail-page layouts](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-55)  
**Parent story:** [SCRUM-50 — Browse simulated rooms and equipment](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-50)  
**Status:** Design proposal for team review; no database or UI implementation is claimed.

## Goal

Define a normalized PostgreSQL design for simulated campus resources and categories, describe their relationships and useful indexes, and sketch the catalog card and resource detail page. The examples use fictional library rooms and equipment.

## 1. Proposed data model

Use `bigint` identity primary keys for entity tables, `timestamptz` for timestamps, and lowercase `snake_case` names. Store resource features in related tables instead of an array or comma-separated string. All names, statuses, categories, and example resources below are proposals for team review.

### `categories`

| Column | Type | Constraints / purpose |
|---|---|---|
| `id` | `bigint` | Identity primary key |
| `slug` | `varchar(80)` | Required, unique stable key such as `group-study` |
| `name` | `varchar(100)` | Required display name such as `Group Study Rooms` |
| `kind` | `varchar(20)` | Required; `room` or `equipment` |
| `created_at` | `timestamptz` | Required, defaults to current time |
| `updated_at` | `timestamptz` | Required; refresh when the row changes |

Proposed fictional categories: `individual-study`, `group-study`, `meeting-rooms`, `laptops`, `projectors`, and `cameras`.

### `resources`

| Column | Type | Constraints / purpose |
|---|---|---|
| `id` | `bigint` | Identity primary key |
| `code` | `varchar(30)` | Required, unique stable code such as `LIB-G202` |
| `category_id` | `bigint` | Required foreign key to `categories.id` |
| `kind` | `varchar(20)` | Required; `room` or `equipment`, must match its category |
| `name` | `varchar(150)` | Required display title |
| `description` | `text` | Optional plain-text summary/detail description |
| `location` | `varchar(200)` | Required human-readable location |
| `capacity` | `integer` | Positive for rooms; `NULL` for equipment |
| `operational_status` | `varchar(30)` | `operational`, `maintenance`, or `out_of_service` |
| `created_at` | `timestamptz` | Required, defaults to current time |
| `updated_at` | `timestamptz` | Required; refresh when the row changes |

Suggested constraints:

- Unique `code`.
- Foreign key from `category_id` to `categories(id)` with deletion restricted while resources exist.
- Check that `kind` is `room` or `equipment`.
- Check that a room has positive capacity and equipment has `NULL` capacity.
- Enforce that a resource's kind matches its category's kind, using a composite foreign key or equivalent database constraint.
- Keep operational status separate from time-slot availability. A resource can be operational and still booked for the selected time.

### `features` and `resource_features`

`features` stores each reusable feature once; `resource_features` links resources to features.

| Table | Columns | Constraints / purpose |
|---|---|---|
| `features` | `id bigint` identity PK, `slug varchar(80)` unique, `name varchar(100)`, timestamps | Reusable labels such as `whiteboard` or `wi-fi` |
| `resource_features` | `resource_id bigint`, `feature_id bigint` | Both foreign keys; composite primary key `(resource_id, feature_id)` |

Add a reverse index on `(feature_id, resource_id)` to support filtering resources by feature. Category and feature slugs make good stable keys for fictional demo data.

## 2. Relationships and indexes

| Relationship | Cardinality |
|---|---|
| Category → Resource | One category has many resources; each resource has one category |
| Resource ↔ Feature | Many-to-many through `resource_features` |

Recommended indexes for catalog operations:

| Index | Why |
|---|---|
| Unique `categories(slug)` | Find category by stable key |
| Unique `resources(code)` | Seed and look up stable demo records |
| `resources(category_id, operational_status)` | Filter by category and status |
| `resources(name, id)` | Stable, searchable display ordering |
| Partial `resources(capacity) WHERE kind = 'room'` | Support minimum-capacity room filters |
| `resource_features(feature_id, resource_id)` | Find resources with selected features |

These indexes are a starting proposal; adjust after implementation queries are known.

## 3. Catalog card wireframes

Proposed catalog route: `/resources`. The catalog supports category, minimum room capacity, feature, and optional time-window filters. Show loading, error, empty, and no-match states. The card title opens the resource detail page.

### Room card — example

**Group Study Room 202**  
Group Study Rooms · `LIB-G202`  
Six-person room for collaborative work  
Demo Campus Library · Floor 2 · Room 202  
**Capacity:** 6 people  
**Features:** Wi-Fi · Whiteboard · Display screen · Accessible entry  
**Status:** Operational  
**Availability:** Select a time to check availability  
**Action:** View Details

### Equipment card — example

**Portable Projector 01**  
Projectors · `EQ-P001`  
Portable projector with HDMI connectivity  
Demo Campus Library · Equipment desk  
**Features:** HDMI · Carrying case  
**Status:** Operational  
**Action:** View Details

Do not render a capacity field on equipment cards. Use readable status text as well as color. Keep cards consistent and make the title and action keyboard-accessible links/buttons.

## 4. Resource detail-page layout

Proposed route: `/resources/:id`.

| Order | Section | Example content |
|---:|---|---|
| 1 | Back navigation | Back to Resources; preserve active filters when possible |
| 2 | Title | Group Study Room 202 |
| 3 | Resource metadata | Group Study Rooms · `LIB-G202` · Operational |
| 4 | Description / rich-text area | A six-person study room with a shared display and whiteboard for collaborative work. |
| 5 | Location | Demo Campus Library, Floor 2, Room 202 |
| 6 | Capacity | 6 people; show only for rooms |
| 7 | Features | Wi-Fi, Whiteboard, Display screen, Accessible entry |
| 8 | Related category | Link to browse all Group Study Rooms |
| 9 | Primary action | **Reserve Room** for rooms; **Reserve Equipment** for equipment, when booking is available |

Treat descriptions as plain text unless the team agrees on a safe rich-text format. Do not inject untrusted HTML. If reservation actions are not connected yet, show an explanatory unavailable state instead of implying a booking was submitted.

## 5. UI states

| State | Expected display |
|---|---|
| Loading | Skeleton content and a clear loading message |
| No catalog data | “No resources have been added yet.” |
| No filter matches | “No resources match your filters.” with a clear-filters action |
| List/detail request error | Explain that content could not load and offer Retry |
| Resource not found | “Resource not found.” with Back to Resources |
| Missing description or features | “No description provided.” / “No features listed.” |
| Maintenance or out of service | Show the status; do not offer an enabled reservation action |
| Booking conflict | Explain that availability changed and refresh the time-slot result |

## 6. SCRUM-55 review checklist

- [ ] Review the proposed fields, category names, status values, relationships, and indexes with the team.
- [ ] Confirm which example categories/resources fit the agreed project scope.
- [ ] Confirm the card metadata and room/equipment differences.
- [ ] Confirm the detail-page content, category link, and distinct call-to-action labels.
- [ ] Commit this design on `SCRUM-55-design-resource-catalog` and link the commit or pull request to SCRUM-55.

This file covers the SCRUM-55 design task only. Implementing database models/migrations, seed scripts, APIs, React components, reservation behavior, or tests should stay with their respective Jira issues unless the team assigns them to you.
