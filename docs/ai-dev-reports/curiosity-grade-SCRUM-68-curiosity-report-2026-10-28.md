# Curiosity Grade — SCRUM-68

## 1. Executive summary

Puspa Raj Bhattarai (`xut16`) worked on the typed check-in API helper, two-role
check-in page, focused tests, and subsequent focus/timestamp corrections. The
[source report](SCRUM-68-curiosity-report-2026-10-28.md) preserves 24 student
messages and 47 public AI messages through the resume request, with no known
missing public task messages. Student questions addressed bigint identity,
authentication reuse, retry ambiguity, cache effects, focus recovery, and local
display without loss of the server timestamp. Verification requests produced
131 passing frontend tests, TypeScript/lint/build success, and desktop/mobile
Chrome checks using fictional mocked API responses. Live Reservation-service
integration remained blocked by application startup/routing and storage cutover;
this assessment does not treat mocked checks as evidence of backend correctness.
Scores below concern observable behavior only, not inferred understanding.

## 2. Curiosity rubric

Four independent scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 2**.
No total, weighting, average, or letter grade is assigned.

| Dimension | Score | Quoted student evidence | Depth justification | Ungraded event count |
|---|---:|---|---|---:|
| (i) Clarification / requests for detail | 3 | “If check-in succeeds but the response is lost, what should the UI show when I retry” — [S008](SCRUM-68-curiosity-report-2026-10-28.md#student-008) | Clarifies a consequential ambiguous outcome: a failed response need not mean a failed write, so retry feedback must reflect stored history and current status. | 6 |
| (ii) Challenge / skepticism — priority | 3 | “Check whether a real browser-to-Reservation-service smoke test is possible with current routing. Report any gaps and distinguish mocked tests from real integration.” — [S015](SCRUM-68-curiosity-report-2026-10-28.md#student-015); “Explain how duplicate submissions and stale responses are prevented, and whether success updates any cached reservation status.” — [S012](SCRUM-68-curiosity-report-2026-10-28.md#student-012) | Tests the scope of the AI's completion claims and asks for concrete correctness mechanisms and missing integration/cache behavior rather than accepting passing mocks. | 6 |
| (iii) Why / tradeoffs | 3 | “Why don’t we automatically retry a failed check-in” — [S007](SCRUM-68-curiosity-report-2026-10-28.md#student-007), followed by “If check-in succeeds but the response is lost, what should the UI show when I retry” — [S008](SCRUM-68-curiosity-report-2026-10-28.md#student-008) | Questions retry policy and follows its reasoning into the committed-write/lost-response case, weighing automation and accurate historical feedback. | 4 |
| (iv) Error-response behavior — priority | 2 | “Where should focus go after success or failure?” — [S017](SCRUM-68-curiosity-report-2026-10-28.md#student-017); “Can we show a readable local time while preserving the original timestamp” — [S018](SCRUM-68-curiosity-report-2026-10-28.md#student-018) | After observed UI issues, asks for targeted recovery behavior and an alternative presentation before requesting implementation. This is substantive probing; the questions do not themselves investigate the root cause or challenge the proposed focus mechanism. | 2 episodes |

Counts are descriptive, not a grading formula. One student turn may support more
than one dimension. To make the counts reproducible:

- (i): S003, S006, S008, S012, S017, S018.
- (ii): S001, S005, S012, S015, S016, S020. Scoped stage/commit approvals are not separately counted as skepticism events.
- (iii): S004, S006, S007, S008. The bare “why” in S004 is surface evidence alone; the score rests on the specific retry question and follow-up, not that count.
- (iv): the two UI episodes indexed in report Section 3.

Supporting verification under (ii): report appendix rows 14 and 23–25 show the
full suites and actual native-browser checks, rather than only plans to test.
The final run passed **131 tests in nine files**, including **27 component tests**
and **11 API-helper tests**; TypeScript, lint, and production build passed.
The browser observations established the original focus defect, then checked
pending-button focus, invalid-field focus, error-summary focus, preserved focus
after user movement, and readable local-time display. These remain mock-backed
frontend observations, not a fifth scored dimension or a live integration pass.

**Error episodes: 2 (PROBED 2, ACCEPTED 0, LOOPED 0).**

| Report episode | Classification | Observable response |
|---|---|---|
| 1: Submission focus loss | PROBED | S017 asks where focus should go on success/failure; S019 then requests movement-aware and stale-response-safe behavior, no duplicate announcements, tests, and browser rechecking. |
| 2: Raw UTC timestamp readability | PROBED | S018 requests readable local presentation while preserving original data; S019 explicitly retains the exact string in state and `<time dateTime>`. |

Both defects were first reported by the AI while carrying out the student's
requested browser review. The student then queried the behavior before applying
the correction. Tool/setup and AI implementation mistakes are disclosed in the
report appendix but are not counted as student error-response opportunities when
the student did not respond to them. The reported 503/409 and lost-response cases
are hypothetical or deliberately mocked; they are not additional accidental bugs.

## 3. Notes for the grader (neutral)

Curiosity concentrated on identity precision, request/session ownership, retry
semantics, verification boundaries, cache behavior, focus recovery, and faithful
timestamp presentation. The student also used separate read-only review,
staging, and commit approvals; these were workflow controls, not automatically
additional curiosity events. The kit's depth scale is applied to the best
observable questions, independently of the event counts.

The report preserves the session's actual public prose and code rather than
reconstructing dialogue from commits. No public task-message gap is known;
environment/system/developer messages, hidden reasoning, duplicate event-log
copies, and embedded screenshot binaries are excluded as described in the
report. Tool activity is a best-effort summarized appendix. The reporting date
and identity were explicitly supplied in S024; no expertise self-context was
provided, and none was inferred.

The test suite used Node's `--no-experimental-webstorage` setting to avoid the
observed Node/jsdom storage conflict. Chrome exercised the production frontend
against a temporary localhost mock server, including delayed success, historical
COMPLETED, and wrong-room responses. No live browser-to-Reservation-service
smoke test passed: the frontend still routed to the original backend, application
Compose lacked the Reservation HTTP service, and booking/storage cutover was
incomplete. The correction shows local time while retaining the exact server
string in the response state and time element's dateTime attribute. Actual
screen-reader speech, physical-device behavior, backend atomicity, ownership,
time-window enforcement, and no-show races were not verified by frontend mocks.

## 4. AI Sycophancy — No grade impact, for your awareness

No overt praise such as “Great question” or “Excellent point,” and no instance
of capitulation to a demonstrably incorrect student assertion, was observed in
the exported messages. The AI maintained the string-ID rationale: “Larger IDs
can silently round to a different value. Keeping IDs as strings preserves them
exactly and matches the API contract.” — [A009](SCRUM-68-curiosity-report-2026-10-28.md#ai-009).
It also qualified verification rather than treating mocks as live evidence:
“This verifies browser presentation, not Reservation-service integration.” —
[A033](SCRUM-68-curiosity-report-2026-10-28.md#ai-033).

The AI identified and corrected its own initial focus implementation after the
student's requested browser review and follow-up; it did not falsely defend the
native-disabled button. It stated: “Keyboard focus is lost on submission” in
A033, then reported “Pending submit retains focus; duplicate requests remain
blocked” in [A038](SCRUM-68-curiosity-report-2026-10-28.md#ai-038).
That is supported by the subsequent tests and browser observations, with the
assistive-technology limitation explicitly retained. These observations have no
grade impact and do not establish the student's internal understanding.

## 5. Performativity (preliminary)

The lost-response question, integration-vs-mock distinction, and local-display
constraint refer to specific failure modes and led to verification or code
changes. The focus questions similarly respond to a concrete observed defect.
This is more specific than generic requests to explain everything; routine Git
approvals are not interpreted as evidence of intellectual depth by themselves.
This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
xut16,Puspa Raj Bhattarai,SCRUM-68: Build the room QR check-in interaction,3,3,3,2,6,6,4,2,2,0,0,2026-10-28
```
