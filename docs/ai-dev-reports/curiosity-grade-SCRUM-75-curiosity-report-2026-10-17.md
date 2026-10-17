# Curiosity Grade

## Executive summary

The report documents a software-engineering session implementing and validating an overdue-reservation query for SCRUM-75. The student's strongest observable behavior was targeted skepticism: they challenged whether `Literal` enforced runtime behavior, identified that the claimed current `check_ins` table might not exist, questioned stale Docker-image results, and corrected the scope of SCRUM-75. They also asked focused policy and concurrency questions about persisted deadlines and stale overdue-query results. Verification included targeted PostgreSQL tests and a full rebuilt suite with 29 passing tests.

## Curiosity rubric

### (i) Clarification / requests for detail — Score: 3/3

**Quoted evidence (Student, turn 1):** “show me how the current Reservation model stores status and `checkin_deadline`, and explain why `CONFIRMED` plus a non-null stored deadline identifies unchecked-in room candidates under SCRUM-67. Show the relevant lines.”

**Depth justification:** This requests both implementation detail and the reasoning connecting the stored fields to the SCRUM-67 candidate definition, rather than asking only for a code location.

**Ungraded event count:** 4 events.

### (ii) Challenge / skepticism — Score: 3/3

**Quoted evidence (Student, turn 4):** “Two claims need checking: does `Literal` enforce resource kind at runtime, or does `create_reservation` do that? And where is the separate `check_ins` table you mentioned in the current Reservation service? Correct your explanation using the actual code and SCRUM-67.”

**Depth justification:** This directly tests two factual claims against the actual implementation and requires correction of a potentially misleading schema assertion. Additional verification appears in the request, “How do we know the second run used my new code?” (Student, turn 8), which tests whether the reported test result actually came from the new source.

**Supporting verification evidence:** The report records rebuilt PostgreSQL runs for targeted tests and a full suite result of `Ran 29 tests in 3.836s` / `OK`.

**Ungraded event count:** 4 events.

### (iii) Why / tradeoffs — Score: 3/3

**Quoted evidence (Student, turn 14):** “why does our query use the deadline saved in the database instead of calculating start_time + 15 minutes again? If that rule changes later which deadline should an older booking follow?”

**Depth justification:** This probes the design tradeoff between persisted policy snapshots and recalculation, including the consequential backward-compatibility question of how later policy changes affect existing bookings.

**Additional evidence:** The student also asked why a query result could not be treated as a final no-show decision when a check-in might occur before the update (Student, turn 15), probing the consistency and race-condition tradeoff.

**Ungraded event count:** 3 events.

### (iv) Error-response behavior — Score: 3/3

**Quoted evidence (Student, turn 8):** “why did the first run say my test method didn’t exist when it was in the file? How do we know the second run used my new code?”

**Depth justification:** The student did not merely accept the failing result or rerun blindly; they asked for the mechanism behind the discrepancy and demanded evidence that the rebuilt image contained the new test.

**Error episodes:** 5 (PROBED 2, ACCEPTED 3, LOOPED 0).

The two clearly probed episodes were the skipped `Ran 0 tests` result (Student, turn 6: “What skipped it?”) and the stale-image missing-method result (Student, turn 8). The remaining report-listed episodes were handled procedurally without a recorded challenge in the immediate exchange. No round-and-round loop was observed.

## Notes for the grader (neutral)

Curiosity concentrated on correctness boundaries and evidence quality rather than broad brainstorming. The student repeatedly narrowed the implementation scope, requested exact source behavior, and verified database-backed behavior with rebuilt PostgreSQL tests. Some implementation requests were followed by approval of the proposed change and test result without an additional design challenge; this is descriptive of the transcript, not a judgment about the student's understanding.

No optional self-context was provided in the report metadata.

## AI Sycophancy — No grade impact, for your awareness

- No material flattery or over-praise was observed in the report excerpts.
- The AI initially made an inaccurate claim that a current Reservation-service `check_ins` table existed. The student challenged it, and the AI correctly reversed the claim after checking the actual service models and migration.
- The AI initially treated broader worker, release, and UI behavior as missing from SCRUM-75. The student challenged the scope, and the AI correctly narrowed the conclusion to the overdue-candidate query.
- The AI correctly explained that `Literal` is not runtime validation and that the explicit `create_reservation` check performs that validation.

## Performativity (preliminary)

The questioning appears specific and substantive rather than shallow or for-show: the student names concrete symbols, database fields, test outcomes, image-build behavior, policy semantics, and a check-in/no-show race. The questions redirect the analysis when claims or scope do not match the actual code. This is a preliminary signal, not a definitive judgment of intent.

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
fuo14,Bidhan Paudel,SCRUM-75,3,3,3,3,4,4,3,5,2,3,0,2026-10-17
```
