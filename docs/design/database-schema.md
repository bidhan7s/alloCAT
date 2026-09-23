# PostgreSQL Database Schema — alloCAT

**Purpose:** implementation-oriented design for the library room and equipment catalog, reservations, waitlists, and equipment custody.  
**Database:** PostgreSQL · **Application:** SQLAlchemy models and Alembic migrations  
**Status:** design proposal; this document does not claim the schema or workflows are implemented.

The initial catalog and six category names follow the SCRUM-50/55 design. All sample inventory is fictional. Confirm policy values and operational rules with the team before encoding them as defaults.

## Design decisions

- Store category and feature values in normalized tables, matching the resource catalog. Resource `kind` and category `kind` must agree.
- Use lowercase `snake_case` identifiers and lowercase values for role, kind, operational status, and workflow status. API layers may map these values to display labels.
- Use `bigint` identity keys for entity tables. Pure many-to-many tables use composite primary keys; they do not need artificial IDs.
- Use `timestamptz` for instants and half-open booking intervals `[start_time, end_time)`. Store instants in UTC; render campus times in `America/Chicago`.
- Preserve booking history. Referenced users, resources, and policies should not be hard-deleted; use `ON DELETE RESTRICT` unless a relationship is explicitly disposable.
- The examples describe constraints and transaction responsibilities. Put cross-row and cross-table invariants in migrations and transactional application logic; a trigger is not assumed unless specified below.

## Common conventions

Entity tables have `id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY`, `created_at timestamptz NOT NULL DEFAULT now()`, and `updated_at timestamptz NOT NULL DEFAULT now()`. A shared database trigger or application hook must refresh `updated_at` on every update; a default alone does not do this. Join tables use composite keys and include timestamps only when their history is needed. Unless marked nullable, columns are `NOT NULL`.

Use `CHECK` constraints for single-row rules, unique constraints/indexes for uniqueness, foreign keys for relationships, and transactions or deferred constraint triggers for invariants spanning rows. All time intervals must be finite with end later than start. In PostgreSQL, express overlap using `tstzrange(start_time, end_time, '[)')`.

## Entity tables

### `users`

| Column | Type | Rules |
|---|---|---|
| `email` | `varchar(255)` | Required, trimmed and lowercase, unique |
| `password_hash` | `text` | Required; hash only, never plaintext |
| `name` | `varchar(100)` | Required, nonblank |
| `role` | `varchar(20)` | `student` or `administrator`; default `student` |
| `status` | `varchar(20)` | `active` or `suspended`; default `active` |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Normalize email before insert and enforce lowercase with a check (`email = lower(email)`) or a case-insensitive unique index. No-show history is derived from reservations with `no_show_at` populated, even if a later workflow marks the reservation expired.

### `categories`

| Column | Type | Rules |
|---|---|---|
| `slug` | `varchar(80)` | Required, unique, lowercase hyphenated |
| `name` | `varchar(100)` | Required, unique, nonblank |
| `kind` | `varchar(20)` | `room` or `equipment` |

Include `UNIQUE (id, kind)` to support the composite resource foreign key. Initial fictional catalog categories: `individual-study`, `group-study`, `meeting-rooms`, `laptops`, `projectors`, `cameras`.

### `features`

| Column | Type | Rules |
|---|---|---|
| `slug` | `varchar(80)` | Required, unique, lowercase hyphenated |
| `name` | `varchar(100)` | Required, unique, nonblank |

### `resources`

| Column | Type | Rules |
|---|---|---|
| `code` | `varchar(30)` | Required, unique stable seed key |
| `category_id` | `bigint` | Required; category foreign key |
| `kind` | `varchar(20)` | `room` or `equipment` |
| `name` | `varchar(150)` | Required, nonblank |
| `description` | `text` | Nullable plain text |
| `location` | `varchar(200)` | Required, nonblank |
| `capacity` | `integer` | Positive for rooms; `NULL` for equipment |
| `operational_status` | `varchar(30)` | `operational`, `maintenance`, `out_of_service`; default `operational` |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Use `FOREIGN KEY (category_id, kind) REFERENCES categories(id, kind) ON DELETE RESTRICT` and check that rooms have positive capacity while equipment has `NULL` capacity. A resource-feature relation is described below. Availability is calculated for a requested interval from operational status, unreleased allocations, and equipment still checked out. Operational status is not booking availability.

Each equipment row represents one physical unit. Pooled quantities and separately reservable seats are outside this initial schema.

### `resource_features`

| Column | Type | Rules |
|---|---|---|
| `resource_id` | `bigint` | FK → `resources(id)` |
| `feature_id` | `bigint` | FK → `features(id)` |

Use `(resource_id, feature_id)` as the primary key. Add a reverse index `(feature_id, resource_id)` for feature filtering. Deleting a resource or feature may cascade through this join table; it must not delete booking history or resources.

### `resource_policies`

A policy overrides defaults for exactly one resource or one category. Nullable fields mean “no override”; they do not imply a default value.

| Column | Type | Rules |
|---|---|---|
| `resource_id` | `bigint` | Nullable FK → `resources(id)`; unique when set |
| `category_id` | `bigint` | Nullable FK → `categories(id)`; unique when set |
| `max_duration_minutes` | `integer` | Nullable; positive when set |
| `reservation_cap` | `integer` | Nullable; positive when set |
| `cap_period_minutes` | `integer` | Nullable; positive when set |
| `waitlist_enabled` | `boolean` | Nullable override |
| `offer_ttl_minutes` | `integer` | Nullable; positive when set |
| `minimum_booking_minutes` | `integer` | Nullable; positive when set |
| `reminder_lead_minutes` | `integer` | Nullable; positive when set |
| `checkin_grace_minutes` | `integer` | Nullable; nonnegative when set |
| `no_show_threshold` | `integer` | Nullable; positive when set |
| `no_show_period_minutes` | `integer` | Nullable; positive when set |
| `penalty_duration_minutes` | `integer` | Nullable; positive when set |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Require exactly one of `resource_id` and `category_id` to be non-NULL. Use partial unique indexes for the nullable scope columns. The earlier 15-minute room grace period is a proposed value, not a universal database default; set it as policy data if the team approves it.

### `reservations`

| Column | Type | Rules |
|---|---|---|
| `user_id` | `bigint` | FK → `users(id)` |
| `resource_id` | `bigint` | FK → `resources(id)` |
| `start_time`, `end_time` | `timestamptz` | Finite; end strictly after start |
| `status` | `varchar(24)` | `confirmed`, `awaiting_checkin`, `active`, `completed`, `cancelled`, `no_show`, `expired` |
| `checkin_deadline` | `timestamptz` | Nullable; stored deadline for deterministic check-in/expiration processing |
| `offer_id` | `bigint` | Nullable unique FK → `offers(id)`; link only for an accepted offer |
| `cancelled_at` | `timestamptz` | Nullable; required when status is `cancelled` |
| `no_show_at` | `timestamptz` | Nullable; required when status is `no_show`; preserve if later expired |
| `released_at` | `timestamptz` | Nullable; when capacity claim was released |
| `completed_at` | `timestamptz` | Nullable; required when status is `completed` |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Add `UNIQUE (id, resource_id, start_time, end_time)` for allocation matching and `UNIQUE (id, resource_id)` for equipment-loan matching. Status/timestamp checks should reject contradictory states. In particular, active capacity-claim statuses are `confirmed`, `awaiting_checkin`, and `active`; terminal statuses must not retain an unreleased allocation. Define the `offer_id` foreign key after `offers` exists to resolve the circular table reference.

The application must derive `user_id` from the authenticated session. Reject past or invalid intervals and resources that are not operational. Time-dependent rules such as “past” must be checked in application/transaction logic, not a `CHECK` constraint.

### `waitlist_entries`

| Column | Type | Rules |
|---|---|---|
| `user_id` | `bigint` | FK → `users(id)` |
| `resource_id` | `bigint` | FK → `resources(id)` |
| `desired_start`, `desired_end` | `timestamptz` | Finite; end strictly after start |
| `status` | `varchar(24)` | `waiting`, `offered`, `claimed`, `offer_expired`, `cancelled`; default `waiting` |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

FIFO order is `(created_at, id)`. Add `UNIQUE (id, user_id, resource_id)` for matching offer foreign keys and a partial unique index on `(user_id, resource_id, desired_start, desired_end)` while status is `waiting` or `offered`.

### `offers`

| Column | Type | Rules |
|---|---|---|
| `waitlist_entry_id` | `bigint` | FK matching waitlist entry, user and resource |
| `user_id`, `resource_id` | `bigint` | Match the source waitlist entry |
| `start_time`, `end_time` | `timestamptz` | Finite; end strictly after start |
| `expires_at` | `timestamptz` | Later than creation time |
| `status` | `varchar(20)` | `pending`, `claimed`, `expired`, `declined`; default `pending` |
| `claimed_at` | `timestamptz` | Nullable; required for `claimed` |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Use a composite foreign key `(waitlist_entry_id, user_id, resource_id)` to the matching unique waitlist key. Add `UNIQUE (id, resource_id, start_time, end_time)` for allocation matching and a partial unique index on `waitlist_entry_id WHERE status = 'pending'`.

### `resource_allocations`

This table serializes claims on exclusive resources. Confirmed reservation claims and pending offers share the same overlap protection.

| Column | Type | Rules |
|---|---|---|
| `resource_id` | `bigint` | FK → `resources(id)` |
| `start_time`, `end_time` | `timestamptz` | Finite; end strictly later than start |
| `reservation_id` | `bigint` | Nullable unique FK; matches resource and interval |
| `offer_id` | `bigint` | Nullable unique FK; matches resource and interval |
| `released_at` | `timestamptz` | Nullable; `NULL` means claim currently blocks time |
| `created_at` | `timestamptz` | Claim creation time |

Require exactly one of `reservation_id` and `offer_id`. Composite foreign keys should match `(id, resource_id, start_time, end_time)` on their source tables. Enforce no overlapping unreleased claims:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE resource_allocations
    ADD CONSTRAINT ex_resource_allocations_no_overlap
    EXCLUDE USING gist (
        resource_id WITH =,
        tstzrange(start_time, end_time, '[)') WITH &&
    ) WHERE (released_at IS NULL);
```

The exclusion constraint is the concurrency guard; application-side “check then insert” alone is insufficient. Map exclusion violations to a conflict response. A transaction or deferred constraint trigger must also keep allocation rows consistent with source status: each `confirmed`, `awaiting_checkin`, or `active` reservation and each `pending` offer has exactly one unreleased allocation, and terminal records have none. Release/expire operations update the source and allocation atomically. Accepting an offer locks the offer and transfers the allocation to one reservation in a single transaction; the reservation must match account, resource, and interval. Unique `reservations.offer_id` prevents duplicate claims.

### `check_ins`

| Column | Type | Rules |
|---|---|---|
| `reservation_id` | `bigint` | Unique FK → `reservations(id)` |
| `checked_in_at` | `timestamptz` | Required successful check-in instant |
| `method` | `varchar(20)` | `qr` |
| `created_at` | `timestamptz` | Common creation timestamp |

The reservation uniquely determines account and resource. Enforce that check-ins belong to room reservations in the service transaction or a database constraint trigger. The unique reservation key makes repeated check-in requests idempotent.

### `equipment_loans`

| Column | Type | Rules |
|---|---|---|
| `reservation_id` | `bigint` | Unique FK → `reservations(id)` |
| `resource_id` | `bigint` | FK; matches reservation and equipment kind |
| `checked_out_by` | `bigint` | FK → `users(id)`; administrator recording pickup |
| `checked_out_at` | `timestamptz` | Physical pickup time |
| `returned_by` | `bigint` | Nullable FK → `users(id)` |
| `returned_at` | `timestamptz` | Nullable; at or after pickup |
| `condition_note` | `text` | Nullable; nonblank when supplied |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Use `UNIQUE (reservation_id, resource_id)` and a composite FK to `(reservations.id, reservations.resource_id)`. Return fields must be populated together. Enforce equipment kind and administrator authorization at the service boundary (or with explicit database policy if required). For individually tracked equipment, a partial unique index on `resource_id WHERE returned_at IS NULL` prevents simultaneous custody. A checked-out item remains unavailable until physically returned, even after its booked interval ends. Lock the resource row during checkout and return.

### `user_penalties`

| Column | Type | Rules |
|---|---|---|
| `user_id` | `bigint` | FK → `users(id)` |
| `resource_policy_id` | `bigint` | FK → `resource_policies(id)` |
| `reason` | `text` | Required, nonblank |
| `starts_at`, `expires_at` | `timestamptz` | Expiration later than start |
| `revoked_at` | `timestamptz` | Nullable |
| `event_key` | `varchar(200)` | Unique; retry deduplication |
| `created_at` | `timestamptz` | Common creation timestamp |

### `notifications`

| Column | Type | Rules |
|---|---|---|
| `user_id` | `bigint` | FK → `users(id)` |
| `reservation_id` | `bigint` | Nullable FK → `reservations(id)` |
| `offer_id` | `bigint` | Nullable FK → `offers(id)` |
| `type` | `varchar(40)` | `reservation_confirmation`, `waitlist_offer`, `checkin_reminder` |
| `message` | `text` | Required in-app message |
| `status` | `varchar(20)` | `pending`, `sent`, `failed`; default `pending` |
| `event_key` | `varchar(200)` | Unique event key; retry deduplication |
| `attempt_count` | `integer` | Nonnegative; default `0` |
| `next_attempt_at` | `timestamptz` | Nullable retry/delivery time |
| `sent_at`, `read_at` | `timestamptz` | Nullable |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Require a reservation link for confirmations/reminders and an offer link for waitlist offers; linked recipient must match the reservation/offer owner. Insert notification rows in the same transaction as the booking/offer event; process delivery and retry separately.

### `idempotency_requests`

| Column | Type | Rules |
|---|---|---|
| `user_id` | `bigint` | FK → `users(id)` |
| `operation` | `varchar(80)` | Required operation identifier |
| `idempotency_key` | `varchar(255)` | Client request key |
| `request_hash` | `varchar(64)` | Hash of canonical request data |
| `status` | `varchar(20)` | `processing` or `completed` |
| `response_status` | `smallint` | Nullable; HTTP status 100–599 |
| `response_body` | `jsonb` | Nullable; replayable response without credentials |
| `completed_at` | `timestamptz` | Nullable |
| `expires_at` | `timestamptz` | Nullable retention cutoff |
| `created_at`, `updated_at` | `timestamptz` | Common conventions |

Unique `(user_id, operation, idempotency_key)`. Completed records require response status/body and `completed_at`. Commit the idempotency record and successful mutation atomically. Reusing a key with a different request hash is rejected.

## Indexes

Primary keys, unique constraints, and the exclusion constraint create indexes automatically. Add indexes for common catalog, queue, and operational queries:

| Table | Index |
|---|---|
| `resources` | `(category_id, operational_status)`, `(name, id)`, partial `(capacity) WHERE kind = 'room'` |
| `resource_features` | `(feature_id, resource_id)` |
| `reservations` | `(resource_id, start_time)`, `(user_id, start_time)` |
| `reservations` | Partial `(checkin_deadline) WHERE status IN ('confirmed', 'awaiting_checkin')` |
| `reservations` | Partial `(user_id, no_show_at) WHERE no_show_at IS NOT NULL` |
| `waitlist_entries` | `(resource_id, status, created_at, id)` |
| `offers` | `(user_id, status)`, partial `(expires_at) WHERE status = 'pending'`, `(resource_id, start_time)` |
| `equipment_loans` | `(resource_id, checked_out_at)`, `(checked_out_by)`, `(returned_by)` |
| `user_penalties` | `(user_id, expires_at)`, `(resource_policy_id)` |
| `notifications` | `(user_id, status, created_at)`, partial `(next_attempt_at) WHERE status IN ('pending', 'failed')` |
| `idempotency_requests` | `(expires_at)` |

Do not add a GIN array index for features: feature membership is normalized through `resource_features`.

## Relationship overview

- A category has many resources; a resource has one category.
- Resources and features are many-to-many through `resource_features`.
- A user makes reservations and waitlist entries; a waitlist entry can have multiple historical offers.
- A pending offer or active reservation claims a resource interval through `resource_allocations`.
- A reservation can have one check-in and one equipment loan; equipment loan applies only to equipment.
- A user can receive penalties, notifications, and idempotency records.

## Migration and implementation order

1. Create users, categories, features, resources, and `resource_features`.
2. Create policies and reservations (initially without the `offer_id` foreign key).
3. Create waitlist entries and offers; then add the reservation-to-offer foreign key.
4. Create allocations, composite keys/foreign keys, and the exclusion constraint.
5. Create check-ins, equipment loans, penalties, notifications, and idempotency requests.
6. Add supporting indexes and approved status/consistency constraints. Implement the shared `updated_at` behavior and transaction rules in the application and migrations.

Use Alembic migrations as the source of truth; do not run illustrative DDL manually against a database already managed by migrations. Keep resource deletion restricted when history refers to it. Use stable catalog codes and category/feature slugs to seed and look up records; do not hard-code generated IDs.

## Decisions to confirm before implementation

- Whether the team is implementing waitlists, offers, penalties, notifications, idempotency, and equipment custody in the current scope. These are included from the existing draft, but go beyond the initial catalog tasks.
- Whether policy values such as a 15-minute check-in grace period, maximum booking duration, quotas, and offer lifetime are required, and what their approved values are.
- Whether database migrations may create the `btree_gist` extension in the target environment. If not, agree on an equivalent transaction-level locking strategy with the reservation owner.
- Whether the authentication model already owns the `users` table and exact role/status conventions. Reuse it rather than creating a competing account schema.
- Confirm that equipment inventory is one row per physical unit and that seats within a room are not separately reservable.
