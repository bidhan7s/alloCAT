# SCRUM-102 Chat Report

- Student: Bidhan Paudel
- Student ID: fuo14
- Date: 2026-11-11

## Summary

This session investigated the local SCRUM-102 booking-storage cutover without
changing application data or code. The student asked a sequence of questions
about database ownership, migrations, counts, IDs, sequences, overlaps,
deadlines, schema compatibility, backup commands, validation timing, and
rollback. The AI inspected the Compose setup and local PostgreSQL databases,
found six historical bookings in the old backend database and none in the
Reservation database, and documented the findings. The student repeatedly
corrected the plan's backup quoting and validation structure; no import or
restore was run.

## Conversation

### STUDENT
For SCRUM-102, can you first check where our existing booking data lives? Look at the backend, Reservation service, and Waitlist migration setup, then check the two local PostgreSQL databases. Show the current migration revisions and counts for reservations, allocations, check-ins, and waitlist entries. Use only read-only commands and SQL. If a database is unavailable, say so. Please explain which counts come from the old backend database and which come from the Reservation database. Don’t change data or code, run migrations or seed commands, or commit anything.

### AI
## Storage layout

- **Old backend database:** `allocat` on `localhost:5432`
  - Backend owns `reservations` and `resource_allocations`.
  - Waitlist shares this database and owns `waitlist_entries`.
- **Reservation database:** `allocat_reservations`
  - Reservation service owns `reservations`, `resource_allocations`, and `check_ins`.

## Migration revisions

| Database | Migration history | Expected head from code | Live revision |
|---|---|---|---|
| Old backend `allocat` | `0001_baseline → 0002_users → 0003_resource_catalog → 0002_reservations_allocations` | `0002_reservations_allocations` | Unavailable |
| Old backend waitlist history | Independent version table `waitlist_alembic_version` | `0001_waitlist_storage` | Unavailable |
| Reservation `allocat_reservations` | `0001_reservation_storage → 0002_checkin_storage` | `0002_checkin_storage` | Unavailable |

## Database results

Both databases were unavailable: `localhost:5432` refused the connection, `host.docker.internal` was not resolvable, and Docker was not running.

### STUDENT
Can you start Docker Desktop and bring up only `db` and `reservation-db` using the existing Compose setup? Don’t reset volumes. If the host database port is taken, use a free `POSTGRES_PORT`. Run read-only SQL *inside each database container* to show its actual migration revision, whether the expected tables exist, and the row counts for reservations, allocations, check-ins, and waitlist entries. Show the commands and results. Don’t run migrations, seed data, edit files, commit, or push.

### AI
Docker Desktop started successfully.

`5432` was occupied by `docker1-db-1`, so I used `POSTGRES_PORT=5433`.

```bash
POSTGRES_PORT=5433 docker compose up -d db reservation-db
```

Both containers became healthy without resetting volumes. Read-only SQL showed old backend revision `0002_reservations_allocations` with 6 reservations and 6 allocations, no check-ins, and missing Waitlist tables. Reservation revision was `0002_checkin_storage` with zero reservations, allocations, and check-ins.

No migrations, seeds, file edits, commits, or pushes were performed.

### STUDENT
The live check found **6 reservations and 6 allocations in the old backend database**, and **0 in the Reservation database**. Switching booking traffic now would leave those six old bookings out of Reservation-service history. The Waitlist tables are also missing from this local backend database; record that as a finding, without running its migration yet.

**Next small prompt:**

> For SCRUM-102, please inspect just the six old backend reservations and their allocations. Use read-only SQL inside `db`. Show each reservation ID, resource ID, status, start/end time, and whether its allocation has been released. Check whether any reservation has a missing allocation. Don’t print student names or tokens, change data, run migrations, or commit. Explain which bookings could still block a time slot.
**Question to ask after:** “If we copy these bookings into the empty Reservation database, which IDs and links between reservations and allocations must stay the same, and why?”

This is still investigation, so **no commit yet**.

### AI
## Command

```bash
POSTGRES_PORT=5433 docker compose exec -T db \
  psql -U allocat -d allocat -v ON_ERROR_STOP=1
```

## Results

| Reservation ID | Resource ID | Status | Start (UTC) | End (UTC) | Allocation | Released |
|---:|---:|---|---|---|---:|---|
| 1 | 26 | CONFIRMED | 2026-11-03 16:20 | 2026-11-03 16:35 | 1 | No |
| 2 | 26 | CONFIRMED | 2026-11-07 17:00 | 2026-11-07 18:00 | 2 | No |
| 3 | 26 | CONFIRMED | 2026-11-03 17:30 | 2026-11-03 18:00 | 3 | No |
| 4 | 26 | CONFIRMED | 2026-11-04 17:11 | 2026-11-04 18:11 | 4 | No |
| 5 | 26 | CONFIRMED | 2026-11-03 18:00 | 2026-11-03 19:00 | 5 | No |
| 6 | 26 | CONFIRMED | 2026-11-03 19:30 | 2026-11-03 21:00 | 6 | No |

Summary:

```text
reservations with missing allocations: 0
reservations with unreleased allocations: 6
reservations with released allocations: 0
```

All six bookings had unreleased allocations and could block overlapping slots for resource `26`.

### STUDENT
Keep each reservation’s id, user_id, resource_id, booking times, status, and timestamps. Keep each allocation’s id and its reservation_id pointing to the same reservation. Its resource ID and start/end times must match that reservation too—the database checks this relationship. Preserve released_at: an allocation with NULL still blocks the slot, while a released one does not. Changing IDs without a documented mapping could break references and booking history. The local Reservation database is empty, so these six bookings have no ID collision locally; we still need to check any other environment before import.

### AI
[Unavailable: no separate AI reply followed that user response in the recoverable transcript.]

### STUDENT
For SCRUM-102, can you check the reservation IDs and allocation IDs in both databases for collisions? Also inspect their ID sequences using read-only SQL. The old database has IDs 1–6 and the Reservation database currently has no rows. Explain what could happen if we later import IDs 1–6 but forget to advance the Reservation database’s sequences. Show the commands and results. Don’t change data or code, run migrations, or commit. Please answer the explanation yourself instead of asking me to answer it.

### AI
## Old backend database

Read-only results:

```text
reservations IDs:         1, 2, 3, 4, 5, 6
resource_allocations IDs: 1, 2, 3, 4, 5, 6
```

```text
reservations            public.reservations_id_seq           last_value 6
resource_allocations    public.resource_allocations_id_seq   last_value 6
```

## Reservation database

Read-only results:

```text
reservations IDs:         no rows
resource_allocations IDs: no rows
```

```text
reservations            public.reservations_id_seq           last_value NULL
resource_allocations    public.resource_allocations_id_seq   last_value NULL
```

There are currently no row-ID collisions because the Reservation database is empty. If IDs 1–6 are imported explicitly but the target sequences are not advanced, the next normal insert could generate an existing ID and fail with a duplicate primary-key violation.

### STUDENT
For SCRUM-102, can you check for overlapping **unreleased allocations**? Use read-only SQL in each database. Two allocations conflict when they use the same resource and their `[start, end)` times overlap. Show any conflicting pairs, and count how many unreleased bookings are current or future as of the query time. The Reservation database is empty, so explain what that means for cross-database overlaps *locally*. Show the SQL and results. Don’t change data or code, run migrations, or commit. Please explain the results yourself instead of asking me a question.

### AI
## SQL used

In each database, I ran a read-only transaction with:

```sql
a1.resource_id = a2.resource_id
AND a1.start_time < a2.end_time
AND a2.start_time < a1.end_time
```

This correctly treats intervals as `[start, end)`, so adjacent bookings do not conflict.

## Old backend database

```text
conflicting_pairs: 0
unreleased_current_or_future_bookings: 0
```

## Reservation database

```text
conflicting_pairs: 0
unreleased_current_or_future_bookings: 0
```

The Reservation database is empty, so it has no allocations that can overlap with the old backend database locally. No local cross-database overlap pairs exist.

### STUDENT
Switch to the existing `SCRUM-102-inspect-existing-records-and-d` branch. Add one short file, `docs/scrum-102-local-inventory.md`, containing only the facts we measured: database ownership and migration revisions, row counts, IDs and sequences, the six old historical bookings, the missing Waitlist tables, and the zero overlap result. Clearly label it as a **local inspection on November 11**. Don’t write the cutover procedure yet. Show me the diff and run `git diff --check`. Don’t commit or push.

### AI
Switched to `SCRUM-102-inspect-existing-records-and-d`.

Added [scrum-102-local-inventory.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-local-inventory.md) with the measured local inventory only. No cutover procedure was included.

- `git diff --check`: passed
- Worktree: one uncommitted new file
- No commit or push performed

### STUDENT
For SCRUM-102, can you use read-only SQL to show the six old bookings’ `checkin_deadline` values and whether resource 26 is a room or equipment? Then check `find_overdue_checkins` and `mark_no_show` and tell me which of these rows the worker would try to change if imported today. Don’t change data or code, and please answer the question yourself instead of asking me.

### AI
## Read-only SQL

```bash
POSTGRES_PORT=5433 docker compose exec -T db \
  psql -U allocat -d allocat -v ON_ERROR_STOP=1
```

## Results

```text
reservation_id | resource_id |  status   | checkin_deadline | resource_kind
---------------+-------------+-----------+------------------+--------------
1              | 26          | CONFIRMED | NULL             | EQUIPMENT
2              | 26          | CONFIRMED | NULL             | EQUIPMENT
3              | 26          | CONFIRMED | NULL             | EQUIPMENT
4              | 26          | CONFIRMED | NULL             | EQUIPMENT
5              | 26          | CONFIRMED | NULL             | EQUIPMENT
6              | 26          | CONFIRMED | NULL             | EQUIPMENT
```

`find_overdue_checkins` requires a non-NULL deadline, and `mark_no_show` rejects a NULL deadline. Therefore, if these six records were imported today, the worker would try to change none of them.

### STUDENT
For SCRUM-102, compare the old backend and Reservation-service schemas for `reservations` and `resource_allocations`. Use the migrations and read-only database inspection to check whether the six equipment bookings could be copied with their existing IDs, statuses, times, and release values. List any target constraint or column that needs special handling. Don’t copy rows, change data or code, or commit. Please explain any uncertainty yourself instead of asking me to guess.

### AI
## Read-only inspection

Both live schemas report matching reservation and allocation columns:

- `reservations`: 14 columns
- `resource_allocations`: 8 columns
- IDs: `bigint`, `GENERATED ALWAYS` identity
- Times: `timestamp with time zone`
- `released_at`: nullable

All six source rows had valid time order, matching allocation fields, `CONFIRMED` status, NULL check-in deadlines, and NULL release values.

Special handling is required for explicit identity IDs, advancing sequences, the composite reservation/allocation foreign key, the unreleased-allocation exclusion constraint, and the fact that the target does not verify backend-owned user/resource IDs.

No rows were copied.

### STUDENT
Add a short “Import compatibility” section to `docs/scrum-102-local-inventory.md` using only the results we just checked. Cover the matching columns, the six matching reservation/allocation links, explicit identity IDs and sequences, the composite foreign key, and the fact that the target database cannot itself verify backend user/resource IDs. List the historical `CONFIRMED`/unreleased state as an **unresolved decision**; don’t decide or change it. Keep this to one small file change. Show the diff and run `git diff --check`. Don’t commit or push.

### AI
Updated [scrum-102-local-inventory.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-local-inventory.md) with the short **Import compatibility** section.

- `git diff --check`: passed
- No commit or push performed

### STUDENT
Start a short `docs/scrum-102-cutover-plan.md`. For now, write only the prerequisites, how we pause *all* booking and waitlist writes, and how we back up both databases before an import. Check the existing Compose setup and README so the steps use our actual service names. Keep Waitlist data in the main database. Don’t write the import, validation, or rollback sections yet, and don’t run any of these steps. Show the diff and don’t commit or push. In your reply, explain why stopping only the frontend would not stop all writes.

### AI
Created [scrum-102-cutover-plan.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-cutover-plan.md) containing only:

- Prerequisites
- Pausing all booking/Waitlist writers
- Backups for `allocat` and `allocat_reservations`

Waitlist data remains in the main `allocat` database. Import, validation, and rollback sections were not added.

`git diff --check`: passed.
No commands were executed, and no commit or push was made.

Stopping only `frontend` is insufficient because clients can still write directly to the `backend`, `reservation`, or `waitlist` APIs; `reservation-worker` can also independently update Reservation records.

### STUDENT
Check only `docs/scrum-102-cutover-plan.md`. Make the two backup commands use each database container’s actual `POSTGRES_USER` and `POSTGRES_DB` values. Don’t run the backups or change other sections. Show me the corrected commands and explain how I can check that each dump is readable.

### AI
Updated [scrum-102-cutover-plan.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-cutover-plan.md).

Corrected commands use the actual container database values:

```bash
docker compose exec -T db pg_dump \
  -U allocat \
  -d allocat \
  --format=custom \
  > /secure/backup/allocat-before-scrum-102.dump

docker compose exec -T reservation-db pg_dump \
  -U allocat_reservation \
  -d allocat_reservations \
  --format=custom \
  > /secure/backup/allocat-reservations-before-scrum-102.dump
```

To check readability without restoring:

```bash
pg_restore --list /secure/backup/allocat-before-scrum-102.dump
pg_restore --list /secure/backup/allocat-reservations-before-scrum-102.dump
```

No backups were run. `git diff --check` passed.

### STUDENT
**Still one quoting mistake:** `"$POSTGRES_USER"` is expanded by your **Mac’s shell before** `docker compose exec` runs. It does not read the value inside the container.

Use this exact form for each database:

```
docker compose exec -T db sh -c \
  'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  > /secure/backup/allocat-before-scrum-102.dump

docker compose exec -T reservation-db sh -c \
  'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  > /secure/backup/allocat-reservations-before-scrum-102.dump
```
The **single quotes** keep the variables untouched until `sh` runs inside each container. Ask the other AI to replace just those command blocks with these; don’t run the backups yet.

The file is still ignored by Git, so its `git diff --check` result does not verify it. Once corrected, use `git add -f docs/scrum-102-cutover-plan.md`, then `git diff --cached --check` and `git diff --cached` before your commit.

### AI
Replaced only the two backup command blocks with the exact container-side quoting.

`git add -f` completed, and:

- `git diff --cached --check`: passed
- Staged diff shown above
- Backups were not run
- No commit or push performed

### STUDENT
Add only a “Validation before import” section to `docs/scrum-102-cutover-plan.md`. Explain how to compare source and target counts, IDs, reservation–allocation links, timestamps, and Waitlist data without changing anything. Keep the six historical bookings marked as an unresolved decision. Show the diff; don’t run an import or commit.

### AI
Added only the **Validation before import** section to [scrum-102-cutover-plan.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-cutover-plan.md).

It covers read-only comparisons for counts, IDs, links, timestamps, and Waitlist data, while keeping the six historical bookings as an **unresolved decision**.

- `git diff --check`: passed
- No import or commit performed

### STUDENT
Fix only the new validation section. Separate what we record **before** import (source and target baselines, including missing Waitlist tables) from what we compare **after** import (IDs, links, values, counts). Keep the six historical bookings unresolved. Show the diff; don’t run SQL or commit.

### AI
Revised only the validation section in [scrum-102-cutover-plan.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-cutover-plan.md) to separate:

- Baselines recorded before import
- Comparisons performed after import

The missing Waitlist tables and six historical unresolved bookings remain explicitly documented.

`git diff --check`: passed. No SQL or commit performed.

### STUDENT
Add only a short “Planned import order” section to `docs/scrum-102-cutover-plan.md`. Say what must be decided before import, then describe the order: pause writes and back up, check for ID collisions, copy reservations before their allocations while keeping IDs and timestamps, advance ID sequences, and validate before reopening writes. Keep Waitlist in the old database. Don’t write or run import SQL. Show only this diff; don’t commit.

### AI
Added only the **Planned import order** section to [scrum-102-cutover-plan.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-cutover-plan.md).

`git diff --check`: passed. No import SQL or commit performed.

### STUDENT
Add only a short “Rollback” section to `docs/scrum-102-cutover-plan.md`. Cover what to do if the import fails or the post-import checks do not match: keep writes paused, stop the cutover, restore the Reservation database from its pre-import backup if changes were committed, and verify its original counts and IDs before restarting services. Keep the old backend database and Waitlist data untouched. Don’t run a restore, add import code, or commit. Show the diff.

### AI
Added only the **Rollback** section to [scrum-102-cutover-plan.md](/Users/bidhanpaudel/Desktop/allocat/docs/scrum-102-cutover-plan.md).

`git diff --check`: passed. No restore, import code, or commit performed.

### STUDENT
Make my SCRUM-102 curiosity report from the SCRUM-102 part of this chat. I’m Bidhan Paudel, ID `fuo14`. Keep my questions and your replies in their real order and wording. Include the read-only database findings and the corrections we made to backup quoting and validation timing. Say clearly that no import or restore ran. Mark anything you cannot recover as unavailable. Save it in `docs/ai-dev-reports/`. Don’t grade, commit, or push.

### AI
Saved the report at [SCRUM-102-curiosity-report-2026-11-11.md](/Users/bidhanpaudel/Desktop/allocat/docs/ai-dev-reports/SCRUM-102-curiosity-report-2026-11-11.md).

It includes the investigation transcript, database findings, backup-quoting and validation corrections, evidence appendix, and clearly states that no import or restore ran. Unrecoverable details are marked unavailable.

No grading, commit, or push was performed.

## Notes

The transcript above contains only SCRUM-102 messages and replies recoverable in
this chat. Any unavailable marker identifies wording that could not be recovered
verbatim. Read-only database findings and the backup-quoting and validation-timing
corrections are retained. No import or restore ran. No grading was performed.
