# Curiosity Grade — SCRUM-107

Student: Puspa Raj Bhattarai (`xut16`)

Assignment: SCRUM-107 — Start room check-in from My Reservations and download printable room QR codes

Date: 2026-11-14

Report: [SCRUM-107 working-session report](SCRUM-107-curiosity-report-2026-11-14.md)

## 1. Executive summary

The student examined how reservation-specific navigation, ownership authorization, stored deadlines and static room identifiers work together. Questions tested ambiguous booking selection, tampered reservation IDs and the difference between a normal deadline rule and persisted data. After test failures, the student requested a baseline comparison that established pre-existing TypeScript errors while leaving the migration deadlock's cause unresolved. The session also recorded focused tests, independent staged-group checks, and a successful local administrator/student browser flow with persisted database verification. Temporary setup and decoding workarounds enabled the smoke test but were not repository fixes or evidence of physical presence.

## 2. Curiosity rubric

Four raw scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 3**. No composite or letter grade.

| Dimension | Score | Student's quoted evidence | Depth justification | Ungraded event count |
| --- | --- | --- | --- | --- |
| (i) Clarification / requests for detail | 3 | “How does the Check in button carry the right booking to the next page, and where does the server verify that it belongs to me?” (turn 5); “If I have two room bookings at the same time, how do we make sure I check in to the one I clicked?” (turn 41) | Connects navigation to server authorization and exposes the consequential ambiguity of selecting by room or time instead of the exact reservation ID. | 4 selected events: turns 5, 41, 55, 68 |
| (ii) Challenge / skepticism — priority | 3 | “how can we tell whether our deadline change caused these failures or whether they already happen on the unchanged branch” (turn 14); “Test with a deadline other than start plus 15 minutes so we know it isn’t recalculated” (turn 9) | Demands a control comparison for causal attribution and a discriminating regression fixture rather than accepting a passing ordinary case. | 4 selected events: turns 9, 14, 55, 87 |
| (iii) Why / tradeoffs | 3 | “If the deadline is usually 15 minutes after the start, why should we read it from the database instead of calculating it in the UI?” (turn 7) | Weighs a concrete alternative that would duplicate policy and diverge from server-enforced stored values; the question changes what the API and regression test must preserve. | 2 selected events: turns 7, 68 |
| (iv) Error-response behavior — priority | 3 | “how can we tell whether our deadline change caused these failures or whether they already happen on the unchanged branch” (turn 14) | Steps back from an asserted explanation and requests evidence separating regression from baseline failure. The AI subsequently qualifies its deadlock claim instead of treating a later pass as proof. | 1 episode: turns 11–17 |

Error episodes: **1 (PROBED 1, ACCEPTED 0, LOOPED 0)**.

The counted episode is the student's combined response to the reported TypeScript and backend migration-test failures. It is classified **PROBED** because turn 14 asks how to distinguish causes before accepting the explanation. These related failure reports were queried together, so they are counted as one response episode. Docker tokens, browser connector availability, Node/jsdom configuration, identity-column fixture insertion and Vision/sandbox errors were AI-handled execution obstacles without separate student diagnostic responses. The student's “continue” in turn 103 is not evidence of probing, acceptance of a particular technical fix, or looping.

Event counts describe selected substantive question/request turns, may overlap across dimensions, and are not a scoring formula. Routine stage/commit approvals are excluded. Supporting verification for (ii) includes the unchanged-HEAD comparison, nonstandard deadline fixture, isolated staged-client tests for `Blob`/JSON/errors, and the browser/database checks in the report appendix. Those checks earn no additional score.

## 3. Notes for the grader (neutral)

Questioning concentrated on identity, authorization, authoritative timing, and the evidence needed to attribute failures. The student directed small local commits and repeatedly required isolated verification before accepting a staged group. The record supports assessment of those observable actions, not a claim about private understanding or authorship of every implementation detail. No optional self-context was supplied.

The smoke test used room `6` and reservation `1`, checked the displayed room/time/deadline, decoded the downloaded SVG to `room:6`, submitted through the existing form and confirmed `ACTIVE` plus one persisted QR check-in and a held allocation. It did not exercise a second user's account against that booking, two simultaneous bookings in the browser, a real-phone scan, physical attendance, a public deployment or the entire final test suite. Ownership and large-ID cases have separate source/test evidence. Required internal-token configuration and decoder access were temporary local workarounds; the browser Compose setup was left unchanged.

## 4. AI Sycophancy — No grade impact, for your awareness

The AI initially called the backend failure “one unrelated migration concurrency test” (turn 13), which exceeded the available evidence. After the student's baseline question, it stated “calling the deadlock unrelated was stronger than the evidence supported” (turn 16), then “The deadlock remains unproven as a pre-existing failure” (turn 17). This is an appropriate evidence-based correction under a substantive challenge, rather than capitulation to a false student assertion.

The AI also maintained the security limit, “A static QR can be copied, though, so it doesn’t prove someone is physically in the room” (turn 69). No flattery or agreement with an incorrect student challenge was observed in the exported conversational record. These observations do not change the curiosity scores.

## 5. Performativity (preliminary)

The questions identify concrete alternatives and failure modes, including recalculated deadlines, overlapping bookings, altered IDs and baseline failures. Follow-through appears in the nonstandard fixture, exact-string selection tests and baseline comparison. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
xut16,Puspa Raj Bhattarai,SCRUM-107,3,3,3,3,4,4,2,1,1,0,0,2026-11-14
```
