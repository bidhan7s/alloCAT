# Curiosity Grade — SCRUM-67

## 1. Executive summary

Puspa Raj Bhattarai (`xut16`) worked through the SCRUM-67 authenticated room
check-in contract, context, service, endpoint, and layered tests. The transcript
contains specific questions about ownership, historical eligibility, lazy
resource calls, deadlocks, clock boundaries, SQL writes, and the limits of mocked
tests. An equipment test exposed a validation-order bug; the student requested
a causal explanation and a minimal fix preserving repeat behavior. The recorded
final Docker/PostgreSQL suite passed 218 tests without failures, errors, or skips.
This assessment scores observable questioning, not assumed understanding.

## 2. Curiosity rubric

Four independent scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 3**.
No composite, weighting, average, or letter grade is assigned.

| Dimension | Score | Quoted student evidence | Depth justification | Ungraded count |
|---|---:|---|---|---:|
| (i) Clarification / requests for detail | 3 | “If a valid repeat skips the resource API, can the stored check-in record establish prior room eligibility? Show how our code can safely distinguish a repeat from a first scan.” — [S008](SCRUM-67-curiosity-report-2026-10-26.md#student-008) | Connects prior validation, trusted persistence, and first/repeat classification; asks for the correctness boundary rather than only terminology. | 18 events |
| (ii) Challenge / skepticism — priority | 3 | “Do these tests use a stored deadline different from start plus 15 minutes? If not, could recalculating the deadline incorrectly still pass them? Don’t change code yet.” — [S037](SCRUM-67-curiosity-report-2026-10-26.md#student-037) | Proposes a concrete incorrect implementation that ordinary deadline fixtures could miss, testing whether the evidence discriminates correctness. | 18 events |
| (iii) Why / tradeoffs | 3 | “Why must we lock the reservation before the allocation? What could happen if check-in and the worker lock them in opposite orders” — [S031](SCRUM-67-curiosity-report-2026-10-26.md#student-031) | Probes the failure caused by opposing lock orders and the reason for a shared ordering protocol. | 7 events |
| (iv) Error-response behavior — priority | 3 | “Why does equipment return 500? What’s the smallest fix that keeps repeats free of resource calls? Don’t change code yet.” — [S042](SCRUM-67-curiosity-report-2026-10-26.md#student-042) | Investigates the observed 500 before applying a fix and constrains the correction to preserve resource-free repeats. | 5 episodes |

Verification supports (ii): the evidence appendix records a genuine equipment
failure, PostgreSQL boundary checks with a nondefault stored deadline, statement
inspection beyond row snapshots, observed lock contention, HTTP-to-PostgreSQL
checks, and final full-suite execution. These are supporting evidence, not a
fifth score.

**Error episodes: 5 (PROBED 2, ACCEPTED 3, LOOPED 0).**

| Report episode | Classification | Observable response |
|---|---|---|
| E1: import/type-definition ordering failure | ACCEPTED | The AI corrected it during S032. S033 requested service review and S035 authorized committing it; no question specifically investigated the import cause. |
| E2: equipment returned 500 instead of 409 | PROBED | [S042](SCRUM-67-curiosity-report-2026-10-26.md#student-042) asks why and for the smallest behavior-preserving fix before S043 authorizes it. This is the consequential technical error probe supporting score 3. |
| E3: truncated diff | PROBED | [S058](SCRUM-67-curiosity-report-2026-10-26.md#student-058) requests an alternative delivery format in two batches; S060 follows through. This is a presentation-level probe, not comparable in depth to E2. |
| E4: stale spec validation order | ACCEPTED | S069 authorizes the identified wording correction and verification, without separately probing its cause. |
| E5: stale spec QR-helper reference | ACCEPTED | S073 authorizes the reference correction alongside a new timing test, without separately questioning the helper mismatch. |

The score for (iv) reflects the depth of E2, not the proportion of approvals or
number of episodes. Straightforward acceptance of correct documentation fixes
is not evidence of misunderstanding. The autonomous E1 correction supplies only
limited evidence about student error-response depth. Environmental approval
failures are not counted again as program-error episodes.

## 3. Notes for the grader (neutral)

Counts use distinct student turns as events, at most once per dimension; a turn
may contribute to multiple dimensions. Routine staging/commit requests and
repeated status commands are not automatically counted as curiosity. The event
sets below make the descriptive counts auditable:

- (i): S001, S003, S005, S008, S009, S010, S017, S024, S025, S026, S030, S033, S047, S059, S063, S065, S067, S072.
- (ii): S002, S004, S005, S008, S012, S014, S020, S024, S026, S037, S051, S056, S065, S066, S067, S068, S072, S073.
- (iii): S002, S009, S012, S019, S031, S042, S067.

Questioning concentrated on authorization and transaction/test guarantees;
implementation and Git operations proceeded through narrow approvals. The
student also distinguished UI/routing work from endpoint scope. No optional
self-context was supplied, and no expertise or internal understanding is inferred.
The report retains earlier failures, public AI progress messages, and explicit
code-truncation markers. Metadata identity was recovered from the workspace's
existing report; only this current session is graded.

## 4. AI Sycophancy — No grade impact, for your awareness

No clear flattery/over-praise or concession to a demonstrably incorrect student
claim was observed. When S037 asked whether the fixtures could miss recomputed
deadlines, the AI held the factual boundary: “Yes. The three deadline tests
explicitly store **start + 10 minutes**, rather than the normal start + 15:”.
When the real equipment test failed, it acknowledged “The equipment test exposed
a bug:” and explained the missing-deadline-before-kind ordering rather than
claiming that the suite passed. These are factual examples of maintaining or
correcting a claim under verification, not evidence of the student's knowledge.

## 5. Performativity (preliminary)

Questions refer to concrete failure modes: same-value UPDATEs escaping snapshot
checks (S051), actual transaction overlap (S056), and mocked API tests leaving
integration gaps (S065–S067). This supports a specific, substantive questioning
pattern; it does not establish motive. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
xut16,Puspa Raj Bhattarai,SCRUM-67: Implement the authenticated room check-in endpoint,3,3,3,3,18,18,7,5,2,3,0,2026-10-26
```
