# SCRUM-69 check-in test coverage

Reviewed October 30, 2026 against [SCRUM-69](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-69),
its [parent story](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-44),
and the [check-in contract](scrum-67-room-check-in-api.md).

## Verified attribution

Read-only Git history and added-function diffs were checked on October 30, 2026.
Attribution below follows commit contents and explicit ticket references, not
whether a test happened to exist before this review. Use the rebased commit IDs
currently in this branch's ancestry; earlier IDs reported during development
changed during rebase.

**SCRUM-67 baseline:** [8b55545](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/8b55545e88851f87f5d967cd24a175a6985132f0)
(`REBASE SQUASH OF 12 COMMITS OF SCRUM-67`) adds every S test named in the
acceptance table below, plus CheckInApiTests and CheckInContextTests. Its diff
includes boundary, rejection, repeat, rollback, both check-in/no-show lock-winner,
simultaneous-scan, delayed-clock and mocked-backend HTTP/PostgreSQL tests. Thus
these tests already supplied acceptance evidence before SCRUM-69's additions.
Original constituent commits also identify the work: `31e8d24` (boundaries),
`f1a0e26` (rejections), `5e96926` (repeats), `f9955ac` (rollback/concurrency),
`ed9e203` (endpoint/API tests) and `c2e52a8` (resource-delay boundary). The current
ancestry's squash and its actual additions are the primary attribution evidence.

**SCRUM-69 additions:** each commit below adds exactly the listed test method(s).

| Supporting commit | Added tests | New evidence beyond SCRUM-67 |
| --- | --- | --- |
| [833a7d6](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/833a7d6e1e593c6179231de6754528d7c209c577) — Test first check-in through live services | `test_owned_student_room_first_checkin_commits_qr_and_retains_allocation` | First success through real backend-issued token, account/resource HTTP and Reservation server, with committed PostgreSQL inspection |
| [d385dcb](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/d385dcbc299b7bdb5ff172ede4e49284e39d325e) — Test late repeats through live services | `test_owned_student_room_late_repeat_preserves_all_records` | Real HTTP repeat after stored deadline; complete row snapshots |
| [7d6e886](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/7d6e8863e39af7f35fed36fd635af691be02c959) — Test ownership through live check-in APIs | `test_other_student_checkin_is_hidden_before_and_after_owner_success` | Real second-student token rejected before and after owner success, with no disclosure or storage change |
| [5743883](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/57438839447e0f49b48a445949fcd1aee5a04b96) — Test suspended accounts cannot repeat check-in | `test_inactive_owner_repeat_rejects_previously_issued_token_without_changes` | Live current-account suspension blocks an already-issued token on a stored repeat |
| [d129b7f](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/d129b7fccf1b4756c4b767b98ee266c86212e47d) — Test defensive check-in consistency checks | `test_checkin_missing_room_deadline_returns_internal_error_without_changes`; `test_checkin_broken_allocation_returns_internal_error_and_rolls_back`; `test_checkin_inconsistent_stored_repeat_states_return_internal_error_without_changes` | Previously uncovered defensive service branches, generic 500, unchanged committed records and ended transactions |

SCRUM-69 therefore adds **seven test methods: four live and three PostgreSQL
service tests**. It reuses SCRUM-67's rule/boundary/concurrency coverage rather
than claiming those tests as new work.

## Acceptance criteria

`S` names refer to `BookingServiceTests` in [test_service.py](../reservation-service/tests/test_service.py).
`L` names refer to `LiveBackendIntegrationTests` in [test_backend_integration.py](../reservation-service/integration/test_backend_integration.py).
Names below include the `test_` prefix and identify actual tests, not proposed additions.

| Criterion | SCRUM-67 baseline evidence (S, commit 8b55545) | SCRUM-69 live additions (L, commits above) |
| --- | --- | --- |
| Valid first check-in; atomic QR timestamp and ACTIVE transition; allocation retained | `test_first_checkin_accepts_exact_start`; `test_checkin_http_postgres_first_success`; `test_checkin_atomic_failure_after_flush_rolls_back_and_can_retry`; `test_checkin_atomic_deferred_commit_failure_rolls_back_and_can_retry` | `test_owned_student_room_first_checkin_commits_qr_and_retains_allocation` |
| Invalid QR and wrong-room scans reject without changes | `test_checkin_rejects_malformed_qr_without_changes`; `test_checkin_rejects_wrong_room_qr_without_changes`; `test_checkin_repeat_rejects_malformed_qr_without_writes`; `test_checkin_repeat_rejects_wrong_room_without_writes` | No duplicate live matrix added |
| Equipment cannot use room check-in | `test_checkin_rejects_equipment_without_changes` uses an equipment booking with its normal null deadline | Covered at service level |
| Only the owner can check in, including repeats | `test_checkin_rejects_missing_or_other_owner_without_changes`; `test_checkin_repeat_rejects_other_owner_without_writes` | `test_other_student_checkin_is_hidden_before_and_after_owner_success` checks identical generic 404s, no timestamp disclosure, and unchanged full records |
| First scan requires CONFIRMED | `test_checkin_rejects_ineligible_states_without_changes` includes ACTIVE without a stored check-in | Covered at service level |
| Before start rejects; exact start accepts | `test_first_checkin_rejects_just_before_start_without_changes`; `test_first_checkin_accepts_exact_start` | Live success uses an interior window, not an exact boundary |
| Before stored deadline accepts; exact deadline rejects | `test_first_checkin_accepts_just_before_stored_deadline`; `test_first_checkin_rejects_exact_stored_deadline_without_changes` use a shortened stored deadline | Covered deterministically at service level |
| Repeat preserves original timestamp, including after deadline, without another transition | `test_checkin_repeat_active_before_deadline_preserves_success`; `test_checkin_repeat_active_at_and_after_deadline_preserves_success`; `test_checkin_http_postgres_late_repeat_preserves_original_success` | `test_owned_student_room_late_repeat_preserves_all_records` compares full reservation/allocation/check-in rows |
| Concurrent check-in/no-show leaves consistent state and allocation | `test_checkin_atomic_wins_worker_waits_and_skips`; `test_checkin_atomic_worker_wins_waiting_scan_reloads_no_show`; `test_checkin_atomic_simultaneous_scans_store_one_original_timestamp` | Shared evidence with SCRUM-79; no duplicate live race |

All explicit SCRUM-69 criteria have coverage. Additional contract evidence includes
post-lock/post-resource clock checks, resource rejection/outage tests, API validation
and headers, COMPLETED/EXPIRED repeats, and repeat SQL restricted to SELECTs.
The live `test_inactive_owner_repeat_rejects_previously_issued_token_without_changes`
proves a stored success does not bypass current account verification: the same
backend-issued token receives generic 401 after suspension, all three records remain
unchanged, and the original account status is restored in `finally`.

## Dependencies and fixtures

| Layer | Real components | Simulated components / fixture scope |
| --- | --- | --- |
| PostgreSQL service tests (S) | Production service functions, migrated PostgreSQL, row locks, deferred constraints, transactions | Mock resource callback and controlled service clock; commit hooks coordinate races or inject failures. Deferred-commit failure uses a real PostgreSQL constraint trigger. |
| `test_checkin_http_postgres_*` (S) | Router, account/resource adapters, service and PostgreSQL | In-process TestClient; backend HTTP uses MockTransport; database/settings/client dependencies overridden; controlled clock. |
| [CheckInApiTests](../reservation-service/tests/test_checkin_api.py) and [CheckInContextTests](../reservation-service/tests/test_checkin_context.py) | Request/authentication dependency flow, validation, serialization and headers | Backend HTTP simulated; API service/resource lookup patched; no real database. |
| Isolated live tests (L) | Backend login/JWT issuance, current-account API, first-scan resource API, Reservation HTTP server, separate PostgreSQL databases, worker process | No HTTP mocks or endpoint overrides. SQL only prepares/inspects isolated fixtures; real clocks remain in use. |

Live success fixtures move reservation/allocation times together into an open
window. Late-repeat setup preserves the first HTTP timestamp, puts the deadline
between that timestamp and later database time, and moves the start to deadline
minus 15 minutes. It asserts `start <= check-in < deadline < now < end` without
waiting. Recreating the allocation respects its immediate composite foreign key;
the late adjustment preserves its ID and creation time. Snapshots surround the
request after fixture preparation, not the preparation itself.

Three SCRUM-69 defensive tests in S (commit d129b7f) cover the broader contract:

- `test_checkin_missing_room_deadline_returns_internal_error_without_changes`:
  a null deadline is a committed, schema-permitted fixture. Rejection leaves it null.
- `test_checkin_inconsistent_stored_repeat_states_return_internal_error_without_changes`:
  first establishes service success, then commits each CONFIRMED/AWAITING_CHECKIN/
  CANCELLED/NO_SHOW pairing with that check-in. Terminal lifecycle timestamps and
  allocation releases satisfy schema constraints; these pairings violate the
  application contract, not the database schema.
- `test_checkin_broken_allocation_returns_internal_error_and_rolls_back`:
  missing/released allocations on CONFIRMED cannot be committed. Both attempted
  commits are rejected with SQLSTATE 23514 / `ck_reservations_allocation_state`.
  After explicit rollback, each invalid allocation is recreated only within the
  service session's transaction. Check-in returns generic 500 and rolls back that
  transaction, restoring the previously committed allocation.

All three assert the complete generic INTERNAL_ERROR detail, unchanged committed
reservation/allocation/check-in snapshots, and an ended service transaction.
Production constraints stay enabled: no constraint/trigger is disabled or weakened.

## SCRUM-79 overlap and limitations

[SCRUM-79](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-79) shares the two
check-in/no-show lock-winner tests above. They observe actual PostgreSQL blocking;
the check-in winner is timely, and the worker winner forces a waiting scan to
reload committed NO_SHOW state. Reuse these tests rather than duplicate them.
This is shared coverage for SCRUM-79's requirement, not attribution of their
implementation to SCRUM-79: the two service lock-winner tests were added in the
SCRUM-67 squash 8b55545. The older direct-insert test below originated in
[843bb55](https://bitbucket.org/cs3398-enceladus-f26/allocat/commits/843bb55)
(`SCRUM-76: test check-in wins no-show race`) and is included in ancestor squash
`49a36b0`; it is not a SCRUM-69 addition either.
Its separate timing/recovery evidence includes `test_retrying_mark_no_show_preserves_original_times`,
`test_worker_restart_processes_booking_missed_while_stopped`, and live
`test_worker_releases_overdue_room_booking` (release, retained history and rebooking).
The older `test_mark_no_show_waits_for_check_in_transaction` inserts check-in at the
deadline directly: it proves worker coordination, not first-scan eligibility there.

- Exact timing boundaries and controlled race scheduling are service/PostgreSQL
  tests with a fixed clock and mocked catalog, not distributed HTTP races.
- Live check-in coverage is student success/repeat, ownership and suspension.
  Admin check-in, catalog-change/resource-only-outage repeats, terminal repeats,
  and most rejection branches are not separately exercised through live HTTP.
  Existing role, adapter and no-resource-call tests cover the underlying behavior;
  this is a live-layer limitation, not an uncovered explicit ticket criterion.
- Full live row snapshots prove unchanged final records, not absence of attempted
  writes. Existing service repeat tests additionally inspect executed SQL.
- Account-service 503 is covered by API tests, but not a live stored-repeat outage
  case. The unreachable-backend instance loses account verification too, so it
  cannot demonstrate resource-only outage tolerance with a healthy account API.
- Missing/released allocation defense is necessarily an intermediate-transaction
  test, not a reachable committed-corruption scenario under current constraints.
- These isolated stacks do not verify frontend routing, deployment/cutover or CI
  execution. The commands below verify only the local source supplied to Docker.

## Verification

Full source runs on October 30, 2026 at `d129b7f` (before this documentation-only
attribution update):

| Suite | Total | Passed | Failures | Errors | Skips | Exit | Runner time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Reservation PostgreSQL suite | 225 | 225 | 0 | 0 | 0 | 0 | 3.616s |
| Isolated live integration | 18 | 18 | 0 | 0 | 0 | 0 | 28.283s |

Times exclude build/startup. Counts include the complete suites, not only check-in
tests; parameterized subtests are not separate test-method totals. Expected
PostgreSQL constraint-error logs belong to passing rejection tests, not runner
errors. All four live check-in tests passed in the full live run. Stopped test
containers and networks were removed after verification. No production code or
tests changed during this verification; only this coverage note was added.

Both suites are rebuilt with `--build`; database storage is temporary, networks
internal and no ports published. Commands run from the repository root:

```sh
docker compose -p allocat-reservation-tests -f reservation-service/compose.test.yml up --build --abort-on-container-exit --exit-code-from tests
docker compose -p allocat-reservation-integration -f reservation-service/compose.integration.yml up --build --abort-on-container-exit --exit-code-from live-tests
```
