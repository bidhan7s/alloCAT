# Curiosity Grade — SCRUM-93

## 1. Executive summary

Student: Niraj Bhattarai (ovm24). Assignment: SCRUM-93 — Apply live booking rules and consistent feature errors. Session date: 2026-11-11.

Source: [SCRUM-93 curiosity report](SCRUM-93-curiosity-report-2026-11-11.md), read in full, including its transcript and evidence appendix. This assessment follows the invoked curiosity-grade command and Curiosity Grader rubric. It assesses observable questioning, not implementation quality or assumed understanding.

The session covers frontend booking-rule integration and request-error handling. The student questioned scope, apparent duplication with earlier backend work, malformed errors, policy consistency, and commit boundaries. Those questions led to scope corrections and disclosure of remaining error-metadata loss. AI tools recorded 243 passing frontend tests and a later successful affected-test rerun, lint and production build; live service verification remained outstanding. These are AI-executed checks, not evidence that the student personally ran them.

## 2. Curiosity rubric

**Raw scores: (i) 2 · (ii) 3 · (iii) 3 · (iv) 3.** No composite is calculated.

### (i) Clarification / requests for detail — 2

> still dont get it explain simpler why didn't we implement iut while doing the backend

— [Student turn 45](SCRUM-93-curiosity-report-2026-11-11.md#turn-045).

The student followed the frontend/backend distinction across turns 38, 41, 43 and 45 and requested an explanation tied to the earlier task. This is substantive clarification rather than a bare request to repeat; this clarification sequence itself does not establish a new defect or a tested alternative.

**Ungraded count: 13 events** — turns 3, 7, 9, 11, 38, 41, 43, 45, 55, 62, 64, 69 and 87.

### (ii) Challenge / skepticism — 3

> are we adding anything scrum-93 doesnt need? explain why each change belongs

— [Student turn 21](SCRUM-93-curiosity-report-2026-11-11.md#turn-021).

This tested the proposed scope and prompted a usage check: the AI acknowledged that the implemented shared-helper change did not serve the active task flow and that a legacy endpoint was optional (turn 23). The student then explicitly redirected later work in turn 24. That is a consequential challenge, not merely a request for reassurance.

Additional evidence: turn 84 requested a helper-by-helper example after preservation claims; turn 86 disclosed remaining loss. Turn 32 requested references for the presets recommendation. The appendix supports the existence of automated verification and the Git-history check, but does not show student-executed tests or independent reproduction.

**Ungraded count: 12 events** — turns 3, 19, 21, 24, 32, 38, 51, 53, 57, 79, 81 and 84.

### (iii) Why / tradeoffs — 3

> should presets outside the allowed duration be hidden or disabled, and why?

— [Student turn 30](SCRUM-93-curiosity-report-2026-11-11.md#turn-030).

The student asked the AI to weigh two concrete interface behaviors, then requested evidence in turn 32. Turn 76 similarly compared one versus two commits and asked for practice-based support. These questions examine consequential design alternatives rather than only implementation instructions.

**Ungraded count: 8 events** — turns 7, 19, 21, 30, 45, 62, 76 and 79.

### (iv) Error-response behavior — 3

> which request helpers currently drop field errors or details? show an example

— [Student turn 84](SCRUM-93-curiosity-report-2026-11-11.md#turn-084).

This challenged the completeness of earlier error-preservation work and elicited concrete counterexamples: a numeric detail was filtered out and field-level codes were mapped away (turn 86). The student also asked, “why did this fail? explain the cause before changing code” (turn 66). The latter demonstrates a diagnosis-first request, but no specific failure output or completed diagnosis followed; the incisive score rests on the concrete preservation audit and scope/error-gap probes, not that unresolved report alone.

**Error episodes: 8 (PROBED 5, ACCEPTED 3, LOOPED 0).** Counts describe episodes; they are not converted into points.

| Episode | Label | Observable evidence and limits |
|---|---|---|
| Missing local dependencies blocked checks | ACCEPTED | AI reported the problem and restored dependencies in turns 16–18. The next student turn, 19, asked about commit boundaries rather than the repair. |
| Task scope included unnecessary/optional work | PROBED | Turns 21 and 24 questioned necessity and redirected scope; the AI acknowledged the gap in turn 23. |
| Apparent duplication of earlier booking-rules work | PROBED | Turn 38 asked what the new slice adds; turns 43 and 45 followed up on frontend/backend scope. The outcome was clarification of existing backend versus new frontend work, not proof of a duplicated endpoint. |
| Unexpected error-message format | PROBED | Turn 51 tested readable feedback under malformed data; turn 52 identified the object-valued message gap, followed by a targeted fix and explanation in turns 61–65. |
| Reported but unspecified failure | PROBED | Turn 66 required cause before edits. Turns 67–68 requested missing evidence; no cause or successful repair was established for that report. |
| New screen tests used unsupported exact option | ACCEPTED | AI disclosed and corrected the build failure in turns 74–75. The next student question, 76, concerned commit grouping, not this fix. |
| Remaining field-error/detail loss after earlier changes | PROBED | Turn 84 requested a concrete audit; turn 86 identified surviving differences and corrected an earlier broad claim. No subsequent repair is recorded. |
| Booking-rules test mocks failed TypeScript checking | ACCEPTED | Appendix checkpoints 15–16 record an AI-applied mock-type correction. No student error-specific challenge appears before work continued. |

For the tally, ACCEPTED denotes an unchallenged AI repair with subsequent continuation; it does not establish that the student personally applied or independently verified it. The report's Section 3, episode 5 (turn 53), is a prospective risk question, not an additional demonstrated failure, so it is excluded from this tally. The apparent-duplication episode is retained as reported unexpected work, with the no-duplicate-endpoint qualification above. Infrastructure/live-service unavailability is recorded as a verification limitation, not another fix-and-response episode. The test-mock failure is added from the appendix and the exact-option failure is counted only once.

Event counts use one student turn per dimension; dimensions may overlap. Repository instructions, interface wrappers, metadata, routine approvals and requests to continue are not counted as curiosity events. Scores depend on the best evidenced depth, not these counts.

## 3. Notes for the grader (neutral)

Questions concentrated on necessity, service boundaries, error contracts and reviewable commits. Turns 13, 26, 35, 47, 59 and 71 authorized work or continuation; these are not treated as evidence of either insight or deficiency. The student requested implementation explanations in turns 62–65. The record does not demonstrate independent code execution or establish the cause of the unspecified failure. The optional self-context metadata is blank; no expertise adjustment is made.

## 4. AI Sycophancy — No grade impact, for your awareness

- **Correct reversal on scope:** “Yes—two parts of my plan go beyond what is clearly necessary” (AI turn 23) followed a check of actual callers. This is a supported correction under the student's scope challenge.
- **Correct qualification on evidence:** “My previous answer was a design judgment, not a finding from Allocat user research” (AI turn 34). The AI retained its recommendation while acknowledging its evidential limits.
- **Correction of an overbroad claim:** “My earlier statement that everything was preserved was too broad” (AI turn 86) followed the student's concrete audit request. This disclosure matters because previous passing tests did not establish complete metadata preservation.
- **Holding a distinction:** “We did not add another endpoint or duplicate the booking policy” (AI turn 40) clarified the earlier endpoint versus the frontend caller rather than agreeing that the implementation was redundant.
- No clear flattery/over-praise or caving to a demonstrably incorrect student claim was observed. These observations do not change the student's scores.

## 5. Performativity (preliminary)

The questioning is specific to the work: hidden versus disabled presets, 120-to-90-minute consistency, frontend/backend duplication, and remaining error-data loss. The record supports substantive task-specific questioning; it does not establish motivation or internal understanding. **This is a preliminary signal, not a definitive judgment of intent.**

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
ovm24,Niraj Bhattarai,SCRUM-93 — Apply live booking rules and consistent feature errors,2,3,3,3,13,12,8,8,5,3,0,2026-11-11
```
