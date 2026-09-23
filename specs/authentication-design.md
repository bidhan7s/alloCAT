# Authentication Forms, Validation, and API Contracts

**Task:** SCRUM-12  
**Status:** Design proposal for team review; not an implemented feature  
**Date:** September 23, 2026  
**Owner:** Niraj Bhattarai — authentication/accounts  
**Collaborator:** Puspa Bhattarai — roles/permissions

## Purpose and context

Define registration, login, current-user lookup, form behavior, and the contract between React and FastAPI before implementation. This document supports Sprint 1 requirement S1-01.

References:

- `docs/PRD.md`, sections 4, 12, 13, 15, and 18. Each teammate maintains this local reference; it is not required to be committed with this specification.
- [Database schema](../docs/database-schema.md).
- [Permissions matrix](permissions-matrix.md).
- [Repository conventions](../README.md).

Existing requirements are email/password registration, JWT authentication, student and administrator roles, server-enforced permissions, and simulated campus users. Public registration creates students only. Browsing, search, availability, and reservations require authentication under the permissions matrix. University SSO and production deployment are outside semester scope.

The database schema defines bigint user IDs, lowercase role values `student` and `administrator`, and uppercase account statuses `ACTIVE` and `SUSPENDED`. This specification preserves those decisions. It also preserves the permissions matrix's rule that a registration-supplied role is ignored.

## Selected design decisions

The following fills gaps in the PRD and is proposed for review, rather than represented as previously approved requirements.

| Topic | Proposed decision | Reason |
|---|---|---|
| Paths | `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/users/me` | Combine the PRD path sketch with the README version prefix. |
| Registration | Create account, then redirect to login; no automatic session | Keep session creation in one endpoint. |
| Session | 30-minute bearer access JWT; no refresh token | Small, explicit Sprint 1 scope. |
| Browser storage | React memory only | Avoid persisting tokens in browser storage; accept loss of login on page reload. |
| IDs in JSON | Positive bigint IDs serialized as decimal strings, e.g. `"42"` | Preserve database identity and avoid JavaScript integer precision loss. These are not UUIDs. |
| Email | Trim and lowercase; no university-domain restriction or deliverability lookup | Match the schema and simulated-user scope. |
| Registration password | 15–128 Unicode code points; no required character classes | Permit passphrases and international characters. |
| Duplicate email | `409 EMAIL_ALREADY_REGISTERED` | Clear course-demo feedback; exposes account existence, a documented tradeoff. |
| Errors | Structured object inside the existing `detail` wrapper | Stable frontend handling without parsing English messages. |

Out of scope: password recovery/change, email verification, MFA, remember-me, refresh tokens, public role editing, and administrator-management UI. Email is an unverified login identifier, not proof of campus membership. A trusted development seed process should provision administrator accounts; this is a proposal for the provisioning process left open by the permissions matrix.

## Authentication flow

```text
Register -> validate -> POST /auth/register
  201 -> Login: "Account created. Please sign in."
  409 / 422 -> Display errors and remain on form

Login -> validate -> POST /auth/login
  200 -> Store JWT in memory -> GET /users/me
    200 -> Authenticated -> Resource catalog or saved internal destination
    401 -> Clear authentication -> Login
    network / 5xx -> Retry current-user lookup; no protected content shown
  401 / 422 -> Display errors and remain on form

Protected request -> Backend validates JWT, active user, role, and ownership
  401 -> Clear authentication and private data -> Login
  403 -> Show permission error; retain session

Sign out -> Clear authentication and private data -> Login
Reload / new tab -> Anonymous session
```

Frontend states: `anonymous`, `signingIn`, `loadingUser`, and `authenticated`. Do not render protected content until `/me` succeeds. Do not request `/me` on an anonymous initial load without a token. Both roles use the same login screen and can enter the resource catalog.

Only save known internal application routes as post-login destinations; never redirect to arbitrary external URLs. Do not place passwords or tokens in URLs. Never automatically replay a reservation or other mutation after reauthentication; ask the user to retry the action.

## Form design

Browser routes are `/register` and `/login`, distinct from the API endpoints.

```text
REGISTER                                 LOGIN
Create your Allocat account               Sign in to Allocat
Name                                     Email
[________________________]               [________________________]
Email                                    Password            [Show]
[________________________]               [________________________]
Password             [Show]              [Error or status message]
[________________________]               [ Sign in ]
Use 15–128 characters.                   New to Allocat? Create an account
Confirm password     [Show]
[________________________]
[Error or status message]
[ Create account ]
Already have an account? Sign in
```

### Validation and exact messages

All required API fields must be strings. Reject null, arrays, objects, and implicit type coercion. Count text lengths in Unicode code points on both sides, not JavaScript UTF-16 code units. The backend is authoritative; frontend validation supplies early feedback.

| Field | Rules | Messages |
|---|---|---|
| Registration `name` | Trim surrounding whitespace; 1–100 code points; allow international names, punctuation, and internal spaces | Empty: “Enter your name.” Too long: “Name must be 100 characters or fewer.” |
| `email` on both forms | Trim/lowercase, valid email syntax, maximum 254 characters; backend email library with deliverability checks disabled | Empty: “Enter your email address.” Invalid: “Enter a valid email address.” Too long: “Email must be 254 characters or fewer.” |
| Registration `password` | 15–128 code points; preserve whitespace, case, and Unicode exactly; no trimming, normalization, or truncation | Empty: “Enter a password.” Short: “Use at least 15 characters.” Long: “Use 128 characters or fewer.” |
| `confirmPassword` | Required exact match; frontend only, never sent to the API | Empty: “Confirm your password.” Mismatch: “Passwords do not match.” |
| Login `password` | Required, 1–128 code points; preserve exactly; do not reapply registration minimum length | Empty: “Enter your password.” Long: “Use 128 characters or fewer.” |

The email API limit fits the schema's `varchar(255)`; the schema capacity is not a requirement to accept every 255-character address. Frontend email validation should be basic; do not attempt a separate exhaustive email parser.

### Interaction and accessibility

- Use visible labels, semantic forms, keyboard submission, and logical tab order. Set autocomplete to `name`, `username` for email, `new-password` for registration passwords, and `current-password` for login.
- Mask passwords initially; accessible show/hide buttons must not submit the form. Allow paste and password managers.
- Validate on blur and submit. Once a field has an error, update its feedback as it is corrected. Show no errors on untouched initial fields.
- Associate field messages using `aria-describedby` and `aria-invalid`. Focus the first invalid field after submission; announce form-level messages through a live region.
- Disable duplicate submissions during requests; buttons read “Creating account…” or “Signing in…”. Restore them after failure.
- Preserve name/email on failure. Clear passwords after credential rejection or success. On network/5xx failure, retain passwords only in the mounted form for retry; never persist or log them.
- On registration success, prefill login email using transient frontend state, show “Account created. Please sign in.”, and do not transfer the password.
- Network failure: “Unable to connect. Please try again.” Server failure: “Something went wrong. Please try again.”

## Shared API conventions

Base path: `/api/v1`. Request bodies use `Content-Type: application/json`. JSON properties use camelCase. When using the existing frontend helper with base `/api`, append `/v1/...`, not another `/api` prefix.

Registration accepts only `name`, `email`, and `password` as meaningful input. In accordance with the permissions matrix, discard any supplied `role` value before validation/persistence, regardless of its JSON type. Never copy the request wholesale into a user model. Other unexpected fields, including `status`, `id`, and `confirmPassword`, receive `422`. Login rejects all unexpected fields.

Missing/wrong-type fields, malformed JSON, and non-object JSON bodies return `422`. Unsupported content type returns `415`. Protected requests send `Authorization: Bearer <accessToken>`. Authentication responses and `/me` responses use `Cache-Control: no-store`; every `401` includes `WWW-Authenticate: Bearer`.

This is a JSON login API, not an OAuth2 password-grant API. Document it using an OpenAPI HTTP bearer security scheme. Do not use a form-data-only login parser for these requests. HTTPS is required outside local development.

### Public user response

Registration and `/me` return this object directly. `id` is a positive decimal string without leading zeroes; name/email are normalized as above. `role` is `student` or `administrator`.

```json
{
  "id": "42",
  "name": "Alex Rivera",
  "email": "alex@example.com",
  "role": "student"
}
```

Never return passwords, password hashes, or signing keys. Account status stays internal for these endpoints. Cross-module owners should preserve IDs as strings in TypeScript and JSON instead of converting them to JavaScript numbers.

## Endpoint contracts

### POST `/api/v1/auth/register`

Public endpoint; no required path/query parameters or authorization header. Required body:

```json
{
  "name": "Alex Rivera",
  "email": "alex@example.com",
  "password": "Example phrase for campus 2026!"
}
```

Success is `201 Created` with the public user object. Persist `role=student` and `status=ACTIVE`. No token or cookie is issued. A role supplied by the client has no effect.

Normalize input, hash the password, and insert transactionally. A unique database constraint on canonical email must handle concurrent registrations; a preliminary lookup alone is insufficient. Translate only the email uniqueness violation to `409`, not unrelated database errors.

| Status | Code | Meaning |
|---|---|---|
| 201 | — | Student created; return public user. |
| 409 | `EMAIL_ALREADY_REGISTERED` | Canonical email already exists. |
| 422 | `VALIDATION_ERROR` | Invalid body or fields. |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Request is not JSON. |
| 500 | `INTERNAL_ERROR` | Unexpected backend failure. |

### POST `/api/v1/auth/login`

Public endpoint; no required path/query parameters or authorization header. Required body:

```json
{
  "email": "alex@example.com",
  "password": "Example phrase for campus 2026!"
}
```

Success is `200 OK`:

```json
{
  "accessToken": "<signed-jwt>",
  "tokenType": "bearer",
  "expiresIn": 1800
}
```

`expiresIn` is an integer in seconds from token issuance, matching its 30-minute lifetime. No refresh token or cookie is returned. The frontend next calls `/me`.

| Status | Code | Meaning |
|---|---|---|
| 200 | — | Credentials accepted; access token returned. |
| 401 | `INVALID_CREDENTIALS` | Unknown email, wrong password, or suspended account; same public body for all three. |
| 422 | `VALIDATION_ERROR` | Invalid body or fields. |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Request is not JSON. |
| 500 | `INTERNAL_ERROR` | Unexpected backend failure. |

Verify through a password-hashing library, not plaintext comparison. Perform dummy hash verification for unknown emails to reduce timing differences. Both roles use this endpoint; only `ACTIVE` accounts can sign in.

### GET `/api/v1/users/me`

Requires a bearer JWT. No request body or required query/path parameters. There is no client-selectable user ID: identity comes exclusively from the validated token subject.

| Status | Code | Meaning |
|---|---|---|
| 200 | — | Return current active user's public user object. |
| 401 | `AUTHENTICATION_REQUIRED` | Authorization header absent. |
| 401 | `INVALID_TOKEN` | Malformed header/token, invalid signature/claims, or deleted/suspended user. |
| 401 | `TOKEN_EXPIRED` | Otherwise valid token has expired. |
| 500 | `INTERNAL_ERROR` | Unexpected backend failure. |

Both students and administrators may call `/me`. Database failures must not be misreported as invalid credentials or tokens.

## Error response contract

Retain the repository's `detail` wrapper and propose a structured value for these auth endpoints:

```json
{
  "detail": {
    "code": "VALIDATION_ERROR",
    "message": "Check the highlighted fields.",
    "fieldErrors": [
      {
        "field": "password",
        "code": "TOO_SHORT",
        "message": "Use at least 15 characters."
      }
    ]
  }
}
```

`fieldErrors` is always an array, empty when no field association applies. Entries contain string properties `field`, `code`, and `message`. Use request property names for fields and `body` for malformed/non-object JSON. Return one error per field, prioritizing required/type errors over length/format errors. The frontend branches on codes, not message text.

Field codes: `REQUIRED`, `INVALID_TYPE`, `TOO_SHORT`, `TOO_LONG`, `INVALID_FORMAT`, `UNEXPECTED_FIELD`, and `INVALID_JSON`. Missing fields use the required messages in the form table. Wrong types use “This field must be text.” Unexpected fields use “This field is not allowed.” Malformed JSON uses “Request body must be valid JSON.” A non-object body uses “Request body must be a JSON object.”

| Top-level code | Exact message | Field errors |
|---|---|---|
| `VALIDATION_ERROR` | Check the highlighted fields. | Applicable entries. |
| `EMAIL_ALREADY_REGISTERED` | An account with this email already exists. Please sign in. | One `email` entry, code `ALREADY_REGISTERED`, same message. |
| `INVALID_CREDENTIALS` | Email or password is incorrect. | Empty. |
| `AUTHENTICATION_REQUIRED` | Please sign in to continue. | Empty. |
| `INVALID_TOKEN` | Please sign in again. | Empty. |
| `TOKEN_EXPIRED` | Your session has expired. Please sign in again. | Empty. |
| `FORBIDDEN` | You do not have permission to perform this action. | Empty. |
| `UNSUPPORTED_MEDIA_TYPE` | Send the request as application/json. | Empty. |
| `INTERNAL_ERROR` | Something went wrong. Please try again. | Empty. |

Example login failure, always `401` for invalid credentials:

```json
{
  "detail": {
    "code": "INVALID_CREDENTIALS",
    "message": "Email or password is incorrect.",
    "fieldErrors": []
  }
}
```

Implementation must normalize FastAPI validation/authentication errors to this format. Do not expose raw rejected input in validation responses or logs, since it can contain passwords. Other existing feature specifications may still use different `detail` values; agree on broader adoption with their owners rather than assuming this document changes every endpoint.

## Session and authorization contract

- Issue JWTs using a maintained library and HS256 for this modular monolith. Supply a random secret of at least 32 bytes through backend configuration, shared by replicas; never commit it or expose it to React. Missing required auth configuration must fail startup.
- Require claims `sub` (positive bigint ID as a decimal string), `iat` (Unix seconds), `exp` (`iat + 1800`), `iss` (`allocat-api`), and `aud` (`allocat-web`). Do not include passwords or profile details. JWT payloads are readable, not encrypted.
- Every protected request verifies signature with an explicit HS256 allowlist, all required claims, issuer, audience, valid bigint subject, and expiration. Reject future `iat` values. A token expires when server time is greater than or equal to `exp`; the server is authoritative.
- Load the current user from the database and require `status=ACTIVE`. Resolve the current role from the database, not client state, so suspension and role changes affect subsequent requests immediately.
- Provide reusable current-user and administrator dependencies. Missing/invalid authentication gets `401`; an authenticated student invoking an admin-only endpoint gets `403 FORBIDDEN`.
- Enforce record ownership in protected services/queries according to the permissions matrix. Client-provided IDs and hidden React buttons are not authorization controls. Administrators have only the permissions explicitly described by that matrix.
- Keep tokens in React memory; do not use localStorage, sessionStorage, cookies, or URLs for this design. Attach them only to the configured trusted API origin.
- Logout clears token, user, and private caches. Abort pending protected requests where possible and ignore responses belonging to an ended session. Reloading or opening a new tab starts anonymous. Logout in one tab does not revoke tokens in other tabs.
- No backend logout endpoint is defined in this version: local logout does not revoke a copied token, which remains usable until expiry unless the account is suspended/deleted. Immediate revocation or persistent login requires a separate session design.
- On protected-request `401`, clear the session and show the relevant sign-in message. Keep the session on `403`; show access denied. Network/5xx failures allow retry without falsely reporting expiry. Memory-only storage does not eliminate XSS risk.

## Implementation boundaries

Reuse the schema's `users` identity, email, name, password_hash, role, status, created_at, and updated_at definitions. Do not introduce a second user table or UUID keys. Use salted Argon2id hashes through a maintained library; seed users follow the same hashing convention. Coordinate user-table migration ownership with the schema, permissions, and seed-data owners before writing migrations.

Proposed backend module: `backend/app/modules/auth/`, separating schemas, router, service, repository, and shared dependencies. Proposed frontend module: `frontend/src/features/auth/`, containing forms, typed API calls, and auth state. Reuse the project's API base and centralize protected-request error handling.

The scope intentionally omits email verification, password blocklists, login throttling, persistent sessions, and immediate token revocation. These require an explicit hardening design before public deployment. No rate-limit threshold or account-lockout policy is assumed here.

Technical references: [OWASP authentication guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) for password and generic login-error principles; [FastAPI security guide](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/) for hashing and JWT integration. Its form-based OAuth2 example does not replace this JSON contract.

## Acceptance criteria

These describe future implementation tests; they are not claims of passing tests.

| ID | Scenario | Expected outcome |
|---|---|---|
| AUTH-01 | Valid registration | One `ACTIVE` student, `201` public user response, no token; UI moves to login. |
| AUTH-02 | Validation boundaries | Name 1/100 accepted and blank/101 rejected; registration password 15/128 accepted and 14/129 rejected; count Unicode consistently. |
| AUTH-03 | Password preservation | Case, spaces, and Unicode unchanged; mismatch blocks submission; confirmation never sent. |
| AUTH-04 | Invalid payload | Missing/null/wrong-type/unexpected fields and malformed JSON get documented `422`; unsupported content type gets `415`; no secrets echoed. |
| AUTH-05 | Normalized email | Case/outer-whitespace variants identify the same account for login and duplicate detection. |
| AUTH-06 | Concurrent registration | Two requests for one canonical email yield one `201`, one `409`, and one user row. |
| AUTH-07 | Role injection | Valid registration with `role: "administrator"` still creates a student; client status/id input is rejected. |
| AUTH-08 | Role login | Active student and seeded administrator both log in and receive their correct `/me` identity. |
| AUTH-09 | Credential errors | Unknown email, wrong password, and suspended user produce identical `401` responses. Short nonempty login passwords reach credential verification. |
| AUTH-10 | Token failures | Missing header, altered signature, wrong algorithm/issuer/audience, invalid/missing claims, invalid subject, and future issue time produce documented `401`. |
| AUTH-11 | Expiry | Valid token works before `exp`; rejects at/after `exp` with `TOKEN_EXPIRED`. |
| AUTH-12 | Current account | Suspension/deletion blocks an existing token; role changes affect the next protected request. |
| AUTH-13 | Identity and privacy | `/me` identity comes only from token subject; IDs are decimal strings; no password/hash returned. |
| AUTH-14 | Permission integration | Anonymous catalog/reservation requests get `401`; student admin requests get `403`; another student's private records remain protected. |
| AUTH-15 | Session lifecycle | `/me` completes before protected rendering; reload starts anonymous; logout clears private state and stale responses cannot restore it. |
| AUTH-16 | Failure recovery | `401` clears auth, `403` retains it, network/5xx offers retry, and mutations are not automatically replayed. |
| AUTH-17 | Accessible forms | Labels, keyboard submission, first-error focus, announced messages, show/hide, paste, and password managers work. |
| AUTH-18 | Submission and transport | Pending submissions are not duplicated; controls recover after failure; no-store and bearer-challenge headers and documented JSON shapes are present. |

## Delivery and definition of done

For this design task, deliver this specification with form wireframes, request/response examples, error tables, and acceptance criteria. Review with frontend/backend contributors and the permissions owner. Record any agreed changes here before implementation.

Review decisions include memory-only 30-minute sessions, duplicate-email disclosure, password policy, decimal-string API IDs, administrator seeding, and structured errors. Existing permissions and database contracts remain the baseline; conflicting cross-module proposals must be reconciled explicitly.

Recommended follow-up order:

1. Agree on contracts and migration ownership.
2. Implement backend persistence and auth endpoints with contract/security tests.
3. Implement React forms and session handling against the agreed API.
4. Integrate permissions with resource/reservation endpoints and verify end-to-end behavior.

Submit this file in a SCRUM-12 documentation pull request. Keep local PRD material local, as agreed by the team. This task does not implement authentication code, migrations, or a production deployment.
