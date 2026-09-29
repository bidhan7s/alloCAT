# SCRUM-15: React authentication and first-admin setup

The React app now provides `/register` and `/login`, following the API and validation
contract in `authentication-design.md`. Registration creates a student and returns
to login with an email prefill. Login calls `/users/me` before showing `/resources`,
which currently contains an account welcome screen for the catalog owner to extend.

Authentication screens follow the local `docs/DESIGN.md`: the exact Tailwind color
tokens, Public Sans, maroon header with a gold rule, sandstone page background,
responsive maroon introduction panel and gold-ruled form card, skip link, and
university footer text. Form hints precede inputs; errors and account-created
confirmation use the specified alert and confirmation-panel patterns.

`AuthProvider` supplies `useAuth()` with `user`, `status`, `signIn`, `signOut`,
`retryUser`, and a typed `request<T>(apiRelativePath, options)` for protected calls.
For example, call `request('/v1/resources/availability')`; the provider attaches
the bearer token. JSON mutations must supply their JSON content type and body.
Tokens exist only in React memory, so reloads and new tabs start signed out.
The provider clears the session on expiration or protected-request 401, retains
it on 403 or network/server failures, and aborts or ignores stale requests after
sign-out. Private feature data should live beneath the authenticated route and
be cleared when its components unmount. No mutations are automatically replayed.

Forms validate on blur and submit, focus the first invalid input, associate field
errors with inputs, announce backend messages, allow password visibility toggles,
and prevent duplicate submissions. Passwords are preserved exactly and counted
as Unicode code points. Registration confirmation and role are never sent.

## First administrator

Public registration must remain student-only. The first administrator is created
by a trusted operator using a manual backend command after database migrations:

```powershell
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend python -m app.modules.auth.seed_admin --name "Campus Admin" --email "admin@example.com"
```

The command prompts twice for a hidden password, uses the same Argon2id hashing
as registration, and inserts an ACTIVE administrator. There is no default password,
public setup endpoint, automatic startup seed, or role dropdown. Do not put the
password into command arguments, Git, screenshots, or frontend environment files.
The command targets the database configured for that backend; run it only against
the intended environment. It does not run as part of the frontend feature setup.

Repeating it for the same active administrator leaves the account unchanged.
It refuses to promote an existing student, reactivate a suspended account, or
create another administrator when one already exists. Concurrent seed runs are
serialized using a PostgreSQL transaction advisory lock. Additional admins and
credential recovery need a separate trusted administration process.

Both roles then use the same login screen. Backend database roles remain
authoritative; frontend account labels do not grant permissions.

## Verification

In `frontend/`, run `npm test`, `npm run lint`, `npm run typecheck`, and `npm run build`.
In `backend/`, run `ruff check app/modules/auth/seed_admin.py tests/test_seed_admin.py`
and `pytest tests/test_seed_admin.py`. With PostgreSQL and the API running, verify
registration, duplicate email, invalid login, successful login, sign-out, refresh,
and a manually provisioned administrator login through the browser.

Implementation checks passed: 12 frontend tests, frontend lint/typecheck/production
build, and 34 backend tests (including 8 admin seed tests). The 92 PostgreSQL tests
were skipped because no test database was configured for that test run. Subsequent
local Docker checks confirmed migrations at head, database readiness, both auth
pages responding, and the frontend proxy returning the expected 401 for an
anonymous `/users/me` request. Full browser registration/login, admin provisioning
against PostgreSQL, and visual browser checks were not verified by these tests.
