# SCRUM-98 — Background service authentication

This task supplies restricted authentication, Backend account/resource reads,
Reservation HTTP adapters, and configuration. Public login and student-only
Waitlist access keep their existing bearer-JWT behavior. No database migration
or queue, offer, cap, notification, or completion implementation is included.

## Credentials and permissions

Use `Authorization: Service <opaque-token>`. A human `Bearer` token, even an
administrator's, cannot authorize an internal request. Service credentials also
cannot authorize the existing public user endpoints.

| Caller → receiver | Environment secret | Permission |
| --- | --- | --- |
| Reservation API/worker → Backend | `BACKEND_INTERNAL_TOKEN` | Read only `/api/v1/internal/users/{id}` and `/api/v1/internal/resources/{id}`. |
| Reservation API/worker → Waitlist | `WAITLIST_INTERNAL_TOKEN` | Queue operations protected by `app.internal_auth.require_reservation_service` in SCRUM-86. |

Generate each value independently with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
Accepted values contain 32–128 ASCII letters, digits, `_`, or `-`. There are no
default credentials. Blank/unset credentials disable internal access with a
retryable `503`; invalid configured values fail settings validation. Reservation
rejects reuse of the same credential for both receivers. Store secrets in private
environment configuration, never URLs, JSON bodies, logs, frontend variables,
or source control. Settings redact values in representations and validation errors.

Root Compose passes each receiver only its own credential and passes both to
Reservation and its worker. Native processes need matching values in their own
environment files. Restart caller and receiver together after replacing a token;
rotation temporarily makes outstanding requests retryable until both agree.
Outside local development use HTTPS or an isolated trusted service network. The
public-serving gateway must not publish `/api/v1/internal/` (SCRUM-104/105).

Internal access uses constant-time credential comparison, rejects duplicate or
malformed Authorization headers, and never falls back to a human identity.
Missing/wrong credentials return `401 INVALID_SERVICE_CREDENTIAL` with
`WWW-Authenticate: Service`. Internal responses use `Cache-Control: no-store`.
Neither credential grants public login, administrator actions, or database access.

## Implemented Backend reads

IDs in paths are positive PostgreSQL bigints. Response IDs are decimal strings.
Reads return the current database state, including suspended accounts and
unusable resources, so Reservation can apply eligibility without impersonation.

* `GET /api/v1/internal/users/42` →
  `{"id":"42","role":"student","status":"ACTIVE"}`.
  Roles: `student`, `administrator`; statuses: `ACTIVE`, `SUSPENDED`.
* `GET /api/v1/internal/resources/11` →
  `{"id":"11","kind":"ROOM","status":"ACTIVE"}`.
  Kinds: `ROOM`, `EQUIPMENT`; statuses: `ACTIVE`, `DISABLED`, `MAINTENANCE`, `RETIRED`.

Missing records return `404 ACCOUNT_NOT_FOUND` or `404 RESOURCE_NOT_FOUND`.
No names, email addresses, password hashes, or other account fields are returned.
Database failures return retryable `503`, not a missing/ineligible record.

## Queue integration contract for SCRUM-86

The following payloads are implemented in Reservation's client and contract tests.
**The receiving queue endpoints, durable deduplication, and selection/offer state
changes belong to SCRUM-86/87 and are not implemented or claimed here.**
SCRUM-98 establishes these shapes for that task's server implementation.
The authentication dependency can be attached to its internal APIRouter through
`dependencies=[Depends(require_reservation_service)]`; keep public student routes
separate and reuse `WaitlistRoute` for redacted validation and no-store responses.
This task does not add placeholder queue endpoints that report success.

`POST /api/v1/internal/waitlists/select`:

```json
{
  "operationId": "06656902-8cc1-4bd7-b61c-5262df91e0bd",
  "resourceId": "11",
  "desiredStart": "2026-11-12T14:00:00Z",
  "desiredEnd": "2026-11-12T15:00:00Z",
  "excludedEntryIds": []
}
```

Return `200` with the same `operationId` and `entry` containing `id`, `userId`,
`resourceId`, `desiredStart`, and `desiredEnd`, or explicitly `entry: null` for an
authoritative empty queue. Select from the exact resource/start/end queue in
`(created_at, id)` order; do not expose other queue members. Reservation checks
current account/resource eligibility and the shared cap before offering. Exclude
ineligible entries when making a subsequent selection; this does not cancel them.
The client validates the supplied IDs without imposing an additional queue-size
or candidate-count policy. Selection and eligibility decisions belong to
SCRUM-86/87; a transport or validation failure must never imply an empty queue.

`POST /api/v1/internal/waitlists/acknowledge`:

```json
{
  "operationId": "06656902-8cc1-4bd7-b61c-5262df91e0bd",
  "entryId": "42",
  "offerId": "73"
}
```

Return `200 {"operationId":"06656902-8cc1-4bd7-b61c-5262df91e0bd","entryId":"42","offerId":"73","status":"OFFERED"}`.
The acknowledgment refers to the selected entry and the durable offer, and must
detect a student leaving during selection. Its implementation must return
`409 WAITLIST_ENTRY_NOT_ACTIVE` for that race; Reservation's durable operation
must reconcile the protected capacity/offer rather than assume acknowledgment.

Generate the UUID once in the durable Reservation operation, before making HTTP
calls. Repeat the same operation identifier and identical body after a lost
response or worker restart. Deduplicate by **endpoint + operationId**, binding
each to its original request and replayable result. Reusing an identifier with a
different request is `409 OPERATION_CONFLICT`; changing exclusions starts a new
selection operation. The queue owner must define invalidation/reconciliation of
a replayed selection when its entry has since left. An HTTP client alone cannot
provide exactly-once processing; persistence/recovery belong to SCRUM-86/87.

## Failure and client behavior

`app.internal_clients` reuses injected `httpx.Client` instances and the existing
Backend timeout setting. Waitlist uses `WAITLIST_API_URL` and
`WAITLIST_TIMEOUT_SECONDS` (default 2, greater than 0 and at most 30). Configured
origins cannot contain credentials, a path, query, or fragment. Redirects are not
followed. Tokens go only to the receiver configured for that adapter.
Offset-aware timestamps are normalized to UTC before interval validation and
response correlation, including intervals crossing a repeated daylight-saving hour.

Timeouts, transport errors, redirects, service 401/403, unexpected status codes,
invalid JSON, wrong IDs/intervals, and mismatched operation results return
`503 INTERNAL_DEPENDENCY_UNAVAILABLE`, `retryable: true`, `Retry-After: 5`.
They never become a human session failure, empty queue, successful acknowledgment,
or permission to release capacity. Only a correctly shaped Backend 404 means
missing data. The two documented queue 409 codes require explicit reconciliation.
The adapters perform no automatic mutation retry, database writes, or fallback
to another service's tables. Callers must preserve their durable operation and
protection until a verified outcome is available.

## Verification

Run Backend and Waitlist tests using their existing pytest configurations. Run
Reservation tests from `reservation-service/`. Focused SCRUM-98 tests cover real
service authentication, cross-credential and human-token rejection, sensitive
field minimization, settings, HTTP contract validation, and retryable failures.
Backend PostgreSQL tests use the existing isolated-schema `db` fixture and require
`MIGRATION_TEST_DATABASE_URL`. Skips do not verify persistence. Existing public
authentication and booking suites remain regression checks. No shared database
is reset by these tests.
