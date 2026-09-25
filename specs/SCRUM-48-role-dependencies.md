# SCRUM-48: role dependency integration and merge risks

## Implemented contract

`backend/app/modules/auth/dependencies.py` provides `CurrentUser`,
`require_roles(...)`, `require_student`, and `require_administrator`. Feature
routes use `CurrentUser` for any signed-in user or `Depends(require_administrator)`
for administrator-only actions. The returned `User.id` is the account ID to use
for own-record checks; a role check does not replace record ownership checks.

The shared resolver from SCRUM-14 validates the JWT and loads the active user
from the database on each request. The role checks read that current database
role. Missing or invalid credentials get `401` and a bearer challenge; a valid
but disallowed role gets `403`. Error bodies use the auth contract in
`specs/authentication-design.md`:
`{"detail":{"code":...,"message":...,"fieldErrors":[]}}`.

## Remaining placeholders at feature-route integration

The current checkout has auth and health endpoints, but no resource or reservation
routers. Attach `CurrentUser` to protected catalog, filtering, availability, and
own-account routes when they land. Resource creation (SCRUM-49) should use
`require_administrator`; booking rules call for `require_student`. Keep health,
registration, and login public. Own-record endpoints must also compare the
resource owner with `User.id`; `require_roles` checks roles only.

## Check against the local PRD and database schema

The local-only `docs/PRD.md` requires two human roles, server-side administrator
checks, `403` for students using administrator endpoints, and protection against
access to another student's private reservations (S1-01 and section 15). The
local-only `docs/database-schema.md` defines `users.role` as `student` or
`administrator` and `users.status` as `ACTIVE` or `SUSPENDED`. SCRUM-14 loads an
active user from the database on each protected request, and these role checks
use that loaded role. No private reservation endpoint exists yet, so ownership
enforcement remains for its implementing task.

There is a policy difference to resolve before attaching `require_student` to
booking: `specs/reservation-rules.md` limits booking to students, while
`specs/permissions-matrix.md` allows administrators to book for their own
accounts under the same rules. The PRD describes student booking but does not
settle that administrator case. The generic `require_roles` helper supports
either decision without trusting a client-provided role.

## Rebase and merge risks

- The local SCRUM-48 branch was fast-forwarded to `origin/main` at `d8e03a2` on
  September 25, 2026. It includes SCRUM-14 and SCRUM-56. Future changes to
  `auth/dependencies.py` are the likely conflict point; preserve SCRUM-14's token
  and active-user checks while retaining the role helpers below them.
- This change adds no model or migration, so it creates no migration-head conflict.
  Resource endpoints introduced later still need the dependencies attached.
- Database roles are currently `student` and `administrator`. If their names or
  auth error envelopes change, update the role helpers and tests together. Keep
  `401` for absent or invalid authentication and `403` for insufficient role.
- After another main update, review new protected routers for missing dependencies,
  then run Ruff, pytest, and the relevant API checks before pushing.
