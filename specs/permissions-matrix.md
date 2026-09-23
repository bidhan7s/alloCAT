# Allocat Permissions Matrix

This matrix covers the planned three-sprint product. An "own" action uses the authenticated user's account; a client-supplied user ID does not grant access to another account. All allowed actions remain subject to resource availability, eligibility, state, and configured policies.

| Action | Unauthenticated User | Student | Administrator |
|---|---|---|---|
| View public landing page | Allowed | Allowed | Allowed |
| Register an account | Allowed; creates a student account only | Not applicable | Not applicable |
| Sign in | Allowed | Allowed | Allowed |
| Sign out | Not applicable | Allowed | Allowed |
| Browse resources and view details | Not allowed | Allowed | Allowed |
| Search, filter, and check availability | Not allowed | Allowed | Allowed |
| Create a reservation | Not allowed | Own account, subject to booking rules | Own account, subject to the same booking rules; no override specified |
| View reservations and history | Not allowed | Own records only | Own records and records needed for administration |
| Cancel a reservation | Not allowed | Own eligible reservation, subject to cancellation policy | Own eligible reservation under the same rules; administrative cancellation is not specified |
| Join or leave a waitlist; view position | Not allowed | Own entries only | Own entries under the same rules; administrative changes to others' entries are not specified |
| View, claim, or decline a waitlist offer | Not allowed | Own offers only; claim requires current eligibility | Own offers only under the same rules; no override specified |
| Check in to a room reservation | Not allowed | Own reservation only, within its check-in window | Own reservation only under the same rules; no override specified |
| View notifications | Not allowed | Own notifications only | Own notifications only |
| Create a resource | Not allowed | Not allowed | Allowed |
| Edit a resource | Not allowed | Not allowed | Allowed |
| Disable, retire, or set maintenance state for a resource | Not allowed | Not allowed | Allowed; existing-booking handling remains open |
| Configure supported resource policies | Not allowed | Not allowed | Allowed; unspecified policy values remain open |
| Record equipment pickup and confirmed return | Not allowed | Not allowed | Allowed; equipment only |
| View demand, utilization, reservation, and no-show reports | Not allowed | Not allowed | Allowed |
| Change user roles | Not allowed | Not allowed | Not specified; protected administrator provisioning process to be defined |

## Security Rules

- Public registration always creates a `student` account and ignores any role value sent from the browser.
- The backend is the source of truth for user roles.
- Protected endpoints require a valid authentication token.
- Administrator-only endpoints require both authentication and the administrator role.
- The backend checks record ownership for student actions, including reservations, waitlist entries, offers, check-ins, and notifications. An administrator role alone does not grant a booking or fairness-policy override.
- Changing a role in browser storage or React state cannot grant administrator access.
- Missing or invalid authentication returns `401 Unauthorized`.
- Authenticated users without the required role receive `403 Forbidden`.

The background worker is not a human role in this table. It expires reservations and offers, advances waitlists, and sends notifications through internal, retryable processes.
