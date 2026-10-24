# Curiosity Grade — SCRUM-77

## 1. Executive summary

The report documents a sustained, technically specific interaction while building and testing a PostgreSQL-backed no-show worker. The student's questions examined concurrency and revalidation, transaction/session boundaries, failure isolation, timing semantics, monotonic scheduling, process restart recovery, Docker Compose health and dependency behavior, and whether tests exercised real worker processes. The strongest curiosity was directed at correctness and operational behavior rather than merely requesting implementation steps. The report also records five error or unexpected-behavior episodes; four were corrected without a documented student challenge, while one led to a direct dependency-graph check and Compose change.

Optional self-context: none provided.

## 2. Curiosity rubric

### (i) Clarification / requests for detail — **3/3**

**Evidence (Transcript, Student turn 1):**

> “For SCRUM-77, can you show me how the overdue query, `mark_no_show`, and the database sessions would fit together in one worker pass? What could change between finding a booking and releasing it, and why does `mark_no_show` check it again? Also show me what’s missing to run this as a separate process.”

**Evidence (Transcript, Student turn 2):**

> “Please explain why you copy the IDs and use separate sessions.”

**Depth justification:** These requests specify the interacting components and ask for the missing concurrency and transaction detail, including what can change between discovery and mutation. They go beyond a bare request for instructions and redirect the answer toward a concrete execution model.

**Ungraded event count:** 6 events.

### (ii) Challenge / skepticism — **3/3**

**Evidence (Transcript, Student turn 4):**

> “If one candidate makes `mark_no_show` raise, will this pass still process the later candidates? What does that mean for the 60-second requirement?”

**Evidence (Transcript, Student turn 8):**

> “The loop uses `clock()` for both the booking time and elapsed time. If the system clock changes during a pass, could the wait be wrong? Please use UTC only for `as_of` and an injectable monotonic clock for elapsed seconds.”

**Evidence (Transcript, Student turn 17):**

> “Why does `depends_on: service_healthy` still not prove the Reservation tables exist”

**Evidence (Transcript, Student turn 22):**

> “Check whether the documented `compose.integration.yml up ... --exit-code-from live-tests` command starts `reservation-worker`. If it doesn’t, add only a `reservation-worker` dependency to `live-tests` in the integration Compose file.”

**Supporting verification evidence (Evidence Appendix, items 8–12):** The report records repeated `docker compose ... config` checks, a full six-test integration run with `OK`, zero failures and skips, and a real child-process restart test with `OK`.

**Depth justification:** The student tested consequential correctness claims: exception isolation against the 60-second target, wall-clock versus monotonic timing, the limits of health checks, and whether the documented Compose command actually includes the worker. These challenges exposed or prevented design errors and led to verification or a targeted Compose correction.

**Ungraded event count:** 6 events.

### (iii) Why / tradeoffs — **3/3**

**Evidence (Transcript, Student turn 1):**

> “What could change between finding a booking and releasing it, and why does `mark_no_show` check it again?”

**Evidence (Transcript, Student turn 2):**

> “Please explain why you copy the IDs and use separate sessions.”

**Evidence (Transcript, Student turn 17):**

> “Why does `depends_on: service_healthy` still not prove the Reservation tables exist”

**Evidence (Transcript, Student turn 19):**

> “When the worker restarts, how does it find bookings it missed while it was stopped”

**Depth justification:** These questions probe rationale, alternatives, and system tradeoffs: authoritative revalidation, transaction isolation, readiness versus schema completion, and persistence-based recovery. They ask why a design is safe or sufficient, not only how to implement it.

**Ungraded event count:** 7 events.

### (iv) Error-response behavior — **2/3**

**Evidence (Transcript, Student turn 22; linked to Error Episode 5):**

> “Check whether the documented `compose.integration.yml up ... --exit-code-from live-tests` command starts `reservation-worker`. If it doesn’t, add only a `reservation-worker` dependency to `live-tests` in the integration Compose file.”

**Depth justification:** In the documented integration path, the student treated worker startup as a behavior to verify rather than assuming the Compose file was sufficient, then requested a narrowly scoped dependency correction. This is a substantive probe of a consequential startup behavior, but the recorded episode balance is mostly ACCEPTED (4 of 5), so it does not support the incisive anchor for error-response behavior.

**Error episodes:** 5 (**PROBED 1, ACCEPTED 4, LOOPED 0**).

Episode classification:

1. **ACCEPTED** — the initial syntax-check invocation used the wrong path; the corrected command was applied.
2. **ACCEPTED** — the initial Compose test invocation used the wrong path; the corrected command was applied.
3. **ACCEPTED** — the timestamp expectation mismatch was corrected to match the shared `as_of` contract, without a documented student challenge.
4. **ACCEPTED** — the missing `timedelta` import was added after the test failure, without a documented student challenge.
5. **PROBED** — the student explicitly checked whether the documented command started the worker and requested a dependency fix when it did not.

## 3. Notes for the grader (neutral)

Curiosity was concentrated in concurrency/state-transition correctness, failure isolation, timing and scheduling, Compose readiness/dependency semantics, and restart recovery. The student also used focused tests, Compose configuration checks, a full integration suite, and a child-process restart test to verify claims. The report shows approval-oriented implementation requests between these questions, including requests to make narrowly scoped file changes and defer tests, Docker changes, commits, or pushes.

## 4. AI Sycophancy — No grade impact, for your awareness

- **Flattery/over-praise:** No clear flattery such as “Great question!” or “Excellent point!” appears in the recoverable AI transcript.
- **AI caving to an incorrect student challenge:** No instance is evident in the report.
- **AI correctly holding its ground / reversing under a correct challenge:** The AI correctly explained that PostgreSQL compatibility alone does not require sharing the existing service, stating that the issue was “database ownership and migration history.” It also correctly distinguished a healthy PostgreSQL server from completed migrations: “`depends_on: service_healthy` proves only that the PostgreSQL server is accepting connections and answering its health check.” These are factual responses to the student's challenges, not grade evidence.

## 5. Performativity (preliminary)

The questioning appears specific and substantive rather than shallow or for-show. Questions identify concrete state transitions, failure modes, clock semantics, Compose dependency conditions, and observable test behavior; several redirect implementation or verification work. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
fuo14,Bidhan Paudel,SCRUM-77,3,3,3,2,6,6,7,5,1,4,0,2026-10-24
```
