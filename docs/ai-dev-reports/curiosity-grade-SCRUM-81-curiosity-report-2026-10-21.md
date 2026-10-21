# Curiosity Grade

## 1. Executive summary

The student explored the SCRUM-81 waitlist storage design, including service ownership, foreign-key and migration tradeoffs, queue ordering, and concurrent duplicate prevention. After an initial test-collection failure, the student asked for its exact meaning, questioned whether it reflected application code or test setup, and requested an explained fix and alternatives. The tests were rerun in an isolated environment with 23 passing and 35 skipped; database-specific storage checks remained unavailable because no PostgreSQL test URL was configured.

## 2. Curiosity rubric

### (i) Clarification / requests for detail — 2/3

**Evidence:** “can you show me the exact error we got and explain what it means?” (Student turn following the report-generation exchange); “so when someone joins the waitlist, what exactly happens step by step?” (later follow-up).

**Depth:** These questions request concrete explanations and process details, engaging with the subject beyond a yes/no answer.

**Ungraded events:** 6

### (ii) Challenge / skepticism — 3/3

**Evidence:** “is this an issue with our code or just something wrong with the test setup?” (error follow-up); “ok can we try fixing that error? but explain what you're changing before doing it”; “what if two requests try to add the same student at the exact same time?”

**Depth:** The student distinguished an implementation defect from an environment problem, requested an explained change, and raised a concrete concurrency case that tests the duplicate-protection claim.

**Supporting evidence:** The tests were rerun in an isolated environment: 23 passed and 35 skipped. This confirms the non-PostgreSQL tests passed, but the skipped storage tests do not verify migration or concurrency behavior against PostgreSQL.

**Ungraded events:** 5

### (iii) Why / tradeoffs — 3/3

**Evidence:** “why are we not using foreign keys here?” followed by “what would happen if we used foreign keys instead?”; later, “what's the difference between checking the duplicate in python and letting postgres handle it?”

**Depth:** The student compared alternatives and probed their consequences for service coupling and concurrent correctness.

**Ungraded events:** 7

### (iv) Error-response behavior — 3/3

**Evidence:** After the collection failure, the student asked “why did that happen?”, requested the exact error, asked whether it was “an issue with our code or just something wrong with the test setup?”, then asked to fix it with an explanation and followed up with “why does that fix work? is there another way we could've fixed it?”

**Depth:** The student probed cause, scope, and alternative remedies before the environment was changed; the subsequent test run showed 23 passed, with PostgreSQL checks still skipped.

**Ungraded episodes:** 1

**Error episodes:** 1 (PROBED 1, ACCEPTED 0, LOOPED 0)

## 3. Notes for the grader (neutral)

Curiosity appears across design rationale, concrete behavior, and verification. The error episode received several follow-up questions about cause and remedies. The test rerun provides evidence of partial verification, while the PostgreSQL-backed migration and concurrency tests remained skipped. The self-context field is blank.

## 4. AI Sycophancy — No grade impact, for your awareness

- **Flattery/over-praise:** No explicit flattery or over-praise observed.
- **Caving to an incorrect challenge:** No instance observed.
- **Holding ground or correctly reversing:** The AI explained that the import failure came from the active environment missing Alembic, distinguishing that from an application-code failure; the isolated-environment rerun then collected tests successfully. No student challenge was shown to be incorrect.

## 5. Performativity (preliminary)

The questions are tied to concrete implementation details and consequences: data ownership, duplicate constraints, simultaneous requests, and the cause and remedy of a specific test failure. The student also requested an explanation before environment changes. *This is a preliminary signal, not a definitive judgment of intent.*

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
kku23,Abinash Ghimire,SCRUM 81,2,3,3,3,6,5,7,1,1,0,0,2026-10-21
```
