# SCRUM-83 — Waitlist controls and positions

[Jira task](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-83).
Depends on the [SCRUM-82 API](scrum-82-waitlist-endpoints.md).

Students open **My Waitlists** at `/my-waitlists`. Resource detail pages link to
the join form; reservation conflicts link with the requested interval prefilled.
The current student-only Jira/API contract supersedes the historical permissions
proposal allowing administrators to join. Anonymous users are sent to sign-in;
administrators receive the existing forbidden page.

The form sends only `resourceId`, `desiredStart`, and `desiredEnd`. Local date/time
inputs are converted to ISO timestamps with UTC offsets. Basic date/order/past
checks run in the browser; the service enforces current configurable booking
limits, resource eligibility, availability, and duplicate constraints. Joining
does not reserve or hold capacity. Available-time errors offer a booking link.

The personal list displays resource links, exact intervals in the browser's
timezone, readable active status, and the server's one-based position. It never
calculates rank from the current student's entries. Confirmed cancellations
remove the card; failed cancellations retain it. Every successful join/leave
refreshes entries and positions, as do the refresh button and window refocus.
Duplicate submissions are blocked synchronously while a mutation is pending;
already-listed exact intervals cannot be joined twice. Mutations are not
automatically retried. Duplicate/stale-entry errors refresh the list.

Loading, empty, success, retry, and stale-data states are distinct. A failed
refresh retains entries and labels their positions potentially outdated. Network
and 5xx errors preserve the existing session and entered times. Actual 401
responses use the existing auth provider to end the session. The private query
client is scoped to the mounted account and cleared on unmount.

Vite must route `/api/v1/waitlists` (including entry DELETE paths) to the separate
Waitlist service before the general backend proxy. Authentication continues
through the existing protected request helper; no token is placed in URLs or
persistent browser storage. Production hosting needs the equivalent reverse
proxy rule when using the default same-origin `/api` base.

Keep `VITE_API_BASE_URL=/api` so requests use that proxy. Native development uses
`BACKEND_PROXY_TARGET=http://localhost:8000`,
`RESERVATION_PROXY_TARGET=http://localhost:8002`, and
`WAITLIST_PROXY_TARGET=http://localhost:8001` in `frontend/.env`. Compose supplies
the container service origins. Restart Vite after changing these settings. An
external API base must provide the equivalent service routing.

Waitlist checks availability against the Reservation service. For a fresh
isolated demo, enable `RESERVATION_ROUTING_SOURCE=reservation_service` so booking
writes and waitlist validation use the same storage, and coordinate the backend's
catalog source as described in [the cutover instructions](../reservation-service/README.md#frontend-routing-and-coordinated-cutover).
Existing booking data must be migrated before switching a shared stack; that
cutover remains separate work. Full operation requires SCRUM-82's configured
service dependencies and migrations.

Verification from `frontend/`: `npm run lint`, `npm run typecheck`, `npm test`,
and `npm run build`. The frontend tests cover request shapes, own-entry display,
positions, join/leave refreshes, duplicate actions, validation, recoverable
failures, stale data, route guards, bearer headers, and 401/503 session behavior.
Service/database concurrency and ownership enforcement remain covered by
SCRUM-82's service tests. No schema or migration changes are required here.

Node 22 is the documented frontend runtime. On Node 25, its experimental Web
Storage globals can interfere with jsdom's existing auth tests. For that runtime,
set `NODE_OPTIONS=--no-experimental-webstorage` for the test process (and its
workers); no application storage behavior needs to change.
