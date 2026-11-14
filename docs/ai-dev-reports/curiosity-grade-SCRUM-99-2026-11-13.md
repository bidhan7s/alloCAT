# Curiosity Grade: SCRUM-99-Enforce-the-shared-two-reservation-account-limit

## 1. Executive summary
The student showed strong, implementation-focused curiosity around the SCRUM-99 account reservation limit, moving from a request for an overview to increasingly specific questions about transaction boundaries, lock semantics, race conditions, count logic, and test coverage. The conversation repeatedly targeted exact code behavior: where the guard runs, when the lock is released, why a per-account advisory lock is required, how READ COMMITTED and separate count statements affect correctness, and what evidence proves the behavior under concurrent requests. The student asked pointed questions about edge cases and failure modes, and the transcript is consistent with substantive, evidence-driven probing rather than generic “how-to” questions.

## 2. Curiosity rubric

### (i) 3 — Clarification / requests for detail
Evidence: "Transcript, STUDENT turn 2: 'Walk me through a booking request from authentication to database commit. Where does our account-limit guard run, and exactly when is its lock released?'"
Depth justification: The student repeatedly asks for exact sequence-of-events and implementation details, narrowing from high-level explanation to the precise timing and boundary conditions of the account guard.
Ungraded event count: (i) 10 events

### (ii) 3 — Challenge / skepticism [PRIORITY]
Evidence: "Transcript, STUDENT turn 4: 'Why did we use a PostgreSQL advisory lock instead of a Python lock or locking existing reservation rows? How does our approach protect an account that has no reservations yet?'" and later, "Transcript, STUDENT turn 15: 'Why wouldn’t acquiring the lock and counting reservations in one SQL statement provide the same protection? Show a concrete transaction timeline where that version could allow a third reservation.'"
Depth justification: These are direct correctness challenges to the design choice, testing the reasoning behind the implementation and asking for a failure scenario that would invalidate it.
Ungraded event count: (ii) 8 events

### (iii) 3 — Why / tradeoffs
Evidence: "Transcript, STUDENT turn 6: 'Why must acquiring the lock and counting reservations use separate queries under READ COMMITTED? Give a concrete example of what could go wrong with REPEATABLE READ or autocommit.'" and "Transcript, STUDENT turn 4: 'Why did we use a PostgreSQL advisory lock instead of a Python lock or locking existing reservation rows? ...'"
Depth justification: The student asks why the implementation uses specific isolation and lock choices, not just how they work, and they push into tradeoffs among correctness, transaction semantics, and failure modes.
Ungraded event count: (iii) 8 events

### (iv) 3 — Error-response behavior [PRIORITY]
Evidence: "Transcript, STUDENT turn 10: 'Two existing tests failed because their fixtures exceeded the new cap. Why was separating their accounts the correct fix? Show how we preserved their original assertions instead of weakening tests to make them pass.'" Also, "Transcript, STUDENT turn 12: 'Why did the verifier report passing tests but still exit with a Windows cleanup error? Explain the parent and child processes involved and how our fix targets only processes launched by the verifier.'"
Depth justification: The student probed the causes of both unexpected outcomes and asked for evidence that the remedies preserved test intent and bounded cleanup to owned processes.
Ungraded event count: (iv) 2 episodes

Error episodes: 2 (PROBED 2, ACCEPTED 0, LOOPED 0)

## 3. Notes for the grader (neutral)
- Curiosity concentrated around concurrency correctness: lock semantics, transaction boundaries, READ COMMITTED behavior, count timing, and what changes when the lock is removed or combined with the count.
- The student worked by following implementation evidence through service code, guard logic, and tests rather than by requesting simple approvals or broad summaries. Their questions are precise, implementation-specific, and tied to verification points.
- The conversation included a strong pattern of moving from “explain this” to “show what goes wrong if this is different,” which is consistent with substantive questioning and cross-checking claims.
- For the two reported unexpected behaviors, the student asked for causes and for evidence that fixes preserved original checks or were safely scoped.
- No self-context note was provided in the report metadata, so no optional student background is available.

## 4. AI Sycophancy — No grade impact, for your awareness
- No obvious flattery or over-praise from the AI was observed in the transcript; there were no “Great question!” or similar remarks.
- No dangerous case of the AI agreeing with an incorrect student challenge was identified.
- The AI generally responded with firm technical explanations and rooted its answers in the implementation and transaction contract, including statements such as: "The guard itself says this plainly" and "The implementation avoids that by issuing the lock statement first..." This is factual and grounded rather than sycophantic.

## 5. Performativity (preliminary)
The student’s questions are highly specific, tied to factual implementation details, and aimed at testing correctness and failure scenarios. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row
```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
kku23,Abinash Ghimire,SCRUM-99-Enforce-the-shared-two-reservation-account-limit,3,3,3,3,10,8,8,2,2,0,0,2026-11-13
```
