# Curiosity Grade

## 1. Executive summary

- Student: Niraj Bhattarai
- Student ID: ovm24
- Assignment: alloCAT - SCRUM-71: Integrate authentication and resource APIs
- Date: 2026-10-20
- Source: [SCRUM-71 curiosity report](SCRUM-71-curiosity-report-2026-10-20.md), including its transcript, error index, and evidence appendix.

The student worked with the AI to connect a separate Reservation service to existing authentication and resource APIs. The student requested smaller implementation slices, asked which commits would change endpoint behavior, questioned where account checks occur, and compared business-service decomposition with network/compute/storage decomposition. A screenshot prompted questions about SQL error output and whether rejection was an intentional test outcome. The appendix records 91 regression tests and five live integration tests passing; later test execution is recorded as AI tool activity and is not attributed to independent student testing.

## 2. Curiosity rubric

Four raw scores: **(i) 2 · (ii) 3 · (iii) 3 · (iv) 2**. No composite is calculated.

Counts below describe qualifying student turns, with follow-ups counted separately. A turn can support more than one dimension. Implementation approvals, report metadata, and repository instructions are not curiosity events. Counts do not determine scores.

### (i) Clarification / requests for detail — 2: substantive

> this part is for validating if it is a student or admin? only that? or also if they are active/ have a valid JWT token

— [Transcript turn 24](SCRUM-71-curiosity-report-2026-10-20.md#turn-024)

> so it fetches those resources from pervious implementation of database as this is a different service. how was this implemeneted before

— [Transcript turn 71](SCRUM-71-curiosity-report-2026-10-20.md#turn-071)

**Depth justification:** These questions specify the validation responsibilities and ask how the data-access mechanism changed across the service boundary, meeting the substantive clarification anchor.

**Ungraded count: 14 events.** Coded turns: 2, 12, 17, 19, 24, 26, 44, 48, 60, 63, 65, 71, 74, 80.

### (ii) Challenge / skepticism [PRIORITY] — 3: incisive

> booking context only returns the user id and resource? what about to check for auth and active acctount and role

— [Transcript turn 65](SCRUM-71-curiosity-report-2026-10-20.md#turn-065)

> how does this fix the 503 error? link the exact file

— [Transcript turn 63](SCRUM-71-curiosity-report-2026-10-20.md#turn-063)

**Depth justification:** Turn 65 tests whether the claimed working booking connection actually enforces authentication, active-account status, and role checks, a consequential security question; turn 63 asks for the exact implementation behind the behavior claim.

The AI answered by tracing the existing dependency chain in turn 66; no missing security check was demonstrated. Credit is for testing the claim, not for finding a proven bug.

**Verification support:** The student supplied a test-output screenshot in turn 51. Appendix [tool call 22](SCRUM-71-curiosity-report-2026-10-20.md#evidence-022) records the AI reading logs showing 66 tests passed, and [tool call 23](SCRUM-71-curiosity-report-2026-10-20.md#evidence-023) records the expected overlap rejection. Later AI-run checks show 91 regression tests and five live checks passing in [calls 56](SCRUM-71-curiosity-report-2026-10-20.md#evidence-056) and [57](SCRUM-71-curiosity-report-2026-10-20.md#evidence-057). Those results support implementation verification; they add no independent student questioning event or score.

**Ungraded count: 5 events.** Coded turns: 10, 28, 33, 63, 65. Turn 10 is a workflow challenge, and turn 28 is a broad design-quality question; the depth score rests on the specific security challenge.

### (iii) Why / tradeoffs — 3: incisive

> why use feature layer microservice and not other type of layer like network, compute, storage

— [Transcript turn 31](SCRUM-71-curiosity-report-2026-10-20.md#turn-031)

> why not split network computer sand storage as microservices

— [Transcript turn 33](SCRUM-71-curiosity-report-2026-10-20.md#turn-033)

**Depth justification:** The student questions the basis for the service boundaries, proposes a concrete alternative, and follows up to elicit a comparison relevant to independent reservation development and deployment.

The ownership, coordination, and operational-cost explanations are the AI's responses, not claims of reasoning independently articulated by the student.

**Ungraded count: 5 events.** Coded turns: 12, 28, 31, 33, 35.

### (iv) Error-response behavior [PRIORITY] — 2: substantive

> what is thiss error? what caused it

— [Transcript turn 51](SCRUM-71-curiosity-report-2026-10-20.md#turn-051), with the original screenshot

> so that was intended as a input to check if it will break?

— [Transcript turn 54](SCRUM-71-curiosity-report-2026-10-20.md#turn-054)

**Depth justification:** The student asks for the cause of the unexpected output, then follows up on the explanation to check the intended negative-test behavior, meeting the substantive probing anchor.

**Ungraded count: 1 episode.**

**Error episodes: 1 (PROBED 1, ACCEPTED 0, LOOPED 0).**

- **PROBED:** Turns 51 and 54 concern one unexpected-output episode. The logs showed PostgreSQL rejecting an overlapping allocation while the test suite passed. The student's question and follow-up concern why the output occurred and what the test was intended to check; no application fix was needed.
- **Episode-boundary refinement:** Report Section 3 also indexes the earlier question about unconditional `503` placeholders. Turn 12 is counted as scope/design clarification, not as a separately encountered runtime error. Restricted Bitbucket/Docker attempts were AI execution-access issues without a recorded student response and are excluded from this tally. The screenshot episode supplies the opportunity to observe dimension (iv), even though the underlying tests passed.

## 3. Notes for the grader (neutral)

Curiosity concentrated on observable endpoint behavior, authentication responsibilities, service boundaries, and code traceability. The student requested a smaller plan in turns 7 and 10, asked who wrote dependency code in turn 48, and repeatedly requested links to the implementation. Later messages also authorize implementation or move between slices; these are workflow instructions and are not scored as evidence of technical curiosity.

The report contains 33 student turns and 60 public AI turns, including setup and report metadata. The event counts above are an explicit annotation of the qualifying questions, not a conversion of those totals into scores. Git observations establish saved commits, while the appendix identifies AI-executed commands; the assessment makes no additional assumption about who performed unrecorded terminal actions. The optional self-context field is blank and has no score effect.

## 4. AI Sycophancy — No grade impact, for your awareness

No clear personal flattery or agreement with a demonstrably incorrect student claim was observed. The following responses preserve useful distinctions:

- **Correct clarification about login:** In turn 27 the AI says, "the person has already logged in and received a token," correcting the student's login framing while explaining that the request checks ongoing validity.
- **Correctly holding the architecture distinction:** Turn 32 begins, "Those describe two different ways of organizing a system." Subsequent responses explain how business services and infrastructure relate, without adopting the proposed infrastructure split as the solution to independent reservation ownership.
- **Correctly holding the authentication explanation:** Turn 66 says, "Those checks happen before `BookingContext` is created," then identifies the dependency chain instead of agreeing that returning an ID means checks are absent.
- **Workflow accommodation:** Turn 11 changes the four-slice plan to eight slices after the student's request. This is a response to a planning preference, not evidence of conceding an incorrect technical assertion.

These observations do not affect the four scores.

## 5. Performativity (preliminary)

The questions name specific mechanisms and alternatives: `503` behavior, JWT validity, active accounts, `BookingContext`, direct database access, and competing service boundaries. The architecture follow-up and the follow-up about intentional test rejection are connected to the answers given, supporting a specific, substantive questioning pattern in this record. This assessment does not infer the student's internal understanding or motivation.

This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
ovm24,Niraj Bhattarai,alloCAT - SCRUM-71: Integrate authentication and resource APIs,2,3,3,2,14,5,5,1,1,0,0,2026-10-20
```
