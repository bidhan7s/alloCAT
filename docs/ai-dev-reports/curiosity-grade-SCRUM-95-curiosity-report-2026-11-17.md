# Curiosity Grade

## 1. Executive summary

Student: Niraj Bhattarai (ovm24). Assignment: SCRUM-95 — Store simple in-app notifications and room reminders. Session date: 2026-11-17. Source: [SCRUM-95 curiosity report](SCRUM-95-curiosity-report-2026-11-17.md).

The report contains 46 student entries and 81 visible AI entries, including interface context and progress updates. The work covered notification storage, owner-only APIs, booking confirmations, offer notices, and room reminders through the existing worker. The student questioned service ownership, scale-dependent architecture, event locations, replay safety, authorization, timing provenance, concurrent check-in, equipment exclusion, and whether tests asserted duplicate prevention. They also redirected commit grouping and questioned the amount of test code. The appendix records AI-executed PostgreSQL checks, ending with 531 passing tests; those results establish verification activity, not student-authored tests or independently demonstrated understanding.

## 2. Curiosity rubric

Four raw scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 2**. No composite is calculated.

| Dimension | Score | Ungraded count | Quoted student evidence and depth justification |
|---|---:|---:|---|
| (i) Clarification / requests for detail | 3 | 16 events | “if a student checks in while the worker is preparing a reminder, could we still save an outdated reminder?” — [turn 94](SCRUM-95-curiosity-report-2026-11-17.md#turn-094). The question specifies a consequential interleaving, exposing the need for shared locking, a post-lock eligibility check, and a policy for reminders saved before check-in completes. |
| (ii) Challenge / skepticism [PRIORITY] | 3 | 9 events | “would our retry tests catch duplicate notifications, or do they only check that processing succeeds?” — [turn 119](SCRUM-95-curiosity-report-2026-11-17.md#turn-119). This distinguishes successful execution from asserting the required invariant and elicited a concrete limitation in some reminder tests. “do we have that anywhere in planning” — [turn 80](SCRUM-95-curiosity-report-2026-11-17.md#turn-080) — also prompted source verification rather than treating a recommendation as an agreed requirement. |
| (iii) Why / tradeoffs | 3 | 5 events | “what could go woring in this kind of implemenation for a application our size vs big tech” — [turn 24](SCRUM-95-curiosity-report-2026-11-17.md#turn-024). Following the ownership and service-communication discussion, this asks how failure modes and architectural costs change with scale, rather than merely copying a large-company design. |
| (iv) Error-response behavior [PRIORITY] | 2 | 3 episodes | “this is also too much for one commit. specially the test file, why is there so mich code there” — [turn 66](SCRUM-95-curiosity-report-2026-11-17.md#turn-066). Together with the patch-workflow correction at turn 45, this questions unexpected deliverables and requests alternatives. The observed probing is substantive but framed around scope, size, and workflow; the student does not identify a specific erroneous assertion or redundant test setup themselves. |

Verification supports (ii): report Evidence E21 records inspection of planning sources after the timing question, and E22 records inspection of actual retry assertions after turn 119. E18 records the full PostgreSQL-backed suite. The AI executed these checks; the record does not show the student independently running them. Passing totals are not extra curiosity points and do not establish complete coverage.

**Error episodes: 3 (PROBED 3, ACCEPTED 0, LOOPED 0).**

| Episode | Classification | Student response and observed result |
|---|---|---|
| Listing and mark-read grouped together despite the requested small checkpoints | PROBED | “i dont agree with this being in one commit. I think 2 would be optimal for this. what's your thought?” — [turn 38](SCRUM-95-curiosity-report-2026-11-17.md#turn-038). The student proposes an alternative; the AI separates the behaviors. |
| Patch instructions and repeated numbering obscure what is already committed | PROBED | “why do this? i already commited one and that is donr. for the changes after first commit (for step 2), i want two commits for that” — [turn 45](SCRUM-95-curiosity-report-2026-11-17.md#turn-045). The student questions the procedure and clarifies completed versus remaining work before proceeding. |
| Booking-confirmation work and its test file exceed the student's desired commit scope | PROBED | “this is also too much for one commit. specially the test file, why is there so mich code there” — [turn 66](SCRUM-95-curiosity-report-2026-11-17.md#turn-066). The AI separates tracking, processing, and scheduling and moves checks into existing suites. |

These are workflow/deliverable mismatches, not three student-debugged runtime failures. Report Section 3 items 4 and 5 are counted under skepticism: unresolved timing and limited assertions were verified, but no resulting runtime defect was reported. The check-in race was hypothetical when raised. Tool-only failures in E03–E14 were handled by the AI without an observable student debugging response; they are not automatically classified as ACCEPTED or LOOPED.

## 3. Notes for the grader (neutral)

Counts use one student message per dimension, with overlap allowed across dimensions. They include procedural clarification as well as technical clarification; they are descriptive and do not determine scores. Repeated questions count as separate events but earn no additional depth credit.

- (i): turns 8, 19, 30, 43, 48, 70, 75, 77, 83, 92, 94, 100, 102, 104, 116, 125.
- (ii): turns 38, 45, 55, 66, 80, 92, 94, 119, 125.
- (iii): turns 17, 21, 24, 52, 55.
- (iv): workflow episodes beginning at turns 38, 45, 66.

Questions concentrated on service boundaries, correctness guarantees, edge cases, and reviewable work units. Progress approvals, commit-format instructions, the timing selection, interface messages, and the report invocation are not themselves scored as curiosity. The student selected booking-start timing after its absence from planning was established. No optional self-context was supplied; no expertise adjustment is made. Neither internal understanding nor authorship of the AI's explanations is inferred.

## 4. AI Sycophancy — No grade impact, for your awareness

- No clear flattery or acceptance of a demonstrably incorrect technical student claim was identified. Agreement alone is not evidence of sycophancy: “two commits would make this easier to review and understand” ([AI turn 39](SCRUM-95-curiosity-report-2026-11-17.md#turn-039)) responds to the student's stated workflow preference.
- The AI says “I misunderstood” ([turn 46](SCRUM-95-curiosity-report-2026-11-17.md#turn-046)), although turn 42 already describes two API commits after storage. This is a broader concession than the evidence requires; numbering and patch handling were confusing, but the earlier split was not shown to be technically wrong.
- The AI appropriately qualifies the timing recommendation: “was my recommendation, not an agreed planning rule” ([turn 82](SCRUM-95-curiosity-report-2026-11-17.md#turn-082)). It then obtains a timing decision rather than inventing a planned value.
- The AI preserves important checks when accepting smaller commits: “not discard the important failure tests” ([turn 67](SCRUM-95-curiosity-report-2026-11-17.md#turn-067)). It also resists a blanket test-coverage claim by acknowledging “There is one weaker area” ([turn 121](SCRUM-95-curiosity-report-2026-11-17.md#turn-121)). These are appropriate qualifications, with no effect on the student's score.

## 5. Performativity (preliminary)

The questions refer to concrete operations and failure conditions: altered notification IDs, repeated reads, duplicate events, timing sources, and check-in during reminder preparation. That specificity supports describing the questioning as substantive. Repeated questions and requests to proceed do not establish intent in either direction. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
ovm24,Niraj Bhattarai,SCRUM-95 — Store simple in-app notifications and room reminders,3,3,3,2,16,9,5,3,3,0,0,2026-11-17
```
