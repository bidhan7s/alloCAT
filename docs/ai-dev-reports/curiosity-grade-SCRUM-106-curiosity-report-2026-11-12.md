# Curiosity Grade — SCRUM-106

Student: Puspa Raj Bhattarai (`xut16`)

Assignment: SCRUM-106 — Validate a genuinely free public host for Allocat

Date: 2026-11-12

Report: [SCRUM-106 working-session report](SCRUM-106-curiosity-report-2026-11-12.md)

## 1. Executive summary

The session documented full-stack hosting requirements, compared free offerings,
and retained Oracle A1 as an unverified candidate. The student examined the
consequences of reclamation, recovery assumptions, and the distinction between
provider documentation and actual account/deployment evidence. A missing
requirements file prompted branch-history checks, questions about the cause,
and comparison of two recovery options before cherry-picking. The work produced
documentation and Git verification, not a deployed app, browser test result,
backup restore, or proof of Oracle access/capacity/HTTPS.

## 2. Curiosity rubric

Four raw scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 3**. No composite or letter grade.

| Dimension | Score | Student's quoted evidence | Depth justification | Ungraded event count |
| --- | --- | --- | --- | --- |
| (i) Clarification / requests for detail | 3 | “If Oracle can reclaim an idle VM, what happens to our no-show worker and saved bookings?” (turn 37) | Connects a provider condition to time-sensitive processing and durable application data, exposing consequential gaps in the candidate assessment. | 7: turns 1, 21, 23, 37, 42, 50, 58 |
| (ii) Challenge / skepticism | 3 | “Separate what the provider documents from what we can confirm about account access, available capacity, billing, persistent storage, and public HTTPS.” (turn 34); “What evidence are we still missing before we can choose Oracle for our app?” (turn 50) | Requires evidence beyond advertised allowances and challenges readiness to select a provider; the reclamation follow-up in turn 37 tests practical suitability. | 7: turns 1, 14, 18, 34, 37, 39, 50 |
| (iii) Why / tradeoffs | 3 | “Why isn’t a persistent Docker volume the same thing as a backup” (turn 42); “What’s the difference between cherry-picking the commit and restoring just the file?” (turn 23) | Probes a recovery assumption with direct consequences for saved bookings and compares Git alternatives before authorizing one. | 4: turns 21, 23, 37, 42 |
| (iv) Error-response behavior | 3 | “If I already committed the requirements file, why isn’t it on my SCRUM-106 branch? Will cherry-pick bring it over without touching my comparison file?” (turn 21) | Investigates the unexpected branch state and safety of the proposed repair, then asks about an alternative in turn 23 before applying it in turn 25. | 1 episode: turns 18–27 |

Error episodes: **1 (PROBED 1, ACCEPTED 0, LOOPED 0)**.
The episode is the committed requirements file missing from the current branch.
The sandbox index-write failure was a tool execution issue with no separate
student response; hypothetical Oracle outages were risk analysis, not observed
failures. Counts describe selected question/request events and can overlap across
dimensions; routine stage/commit approvals are not counted as curiosity events.

Supporting verification for (ii): the report appendix records `git cherry` and
ancestry/path checks, then a before/after checksum confirming the untracked
comparison survived the cherry-pick and a check that `dev` was unchanged.
Whitespace checks and source inspection also occurred; no application test suite
or deployed trial was run. These support the assessment but earn no separate score.

## 3. Notes for the grader (neutral)

Questioning concentrated on operational evidence, data recovery, and branch
history. File creation, staging, and commits proceeded through explicit approvals.
The student clarified that desktop Chrome and mobile emulation were available
but real-phone camera testing was unconfirmed (turn 56). Oracle remains unverified
pending account access, free capacity, and a workable public HTTPS setup; host
operation and recovery still require a trial. No optional self-context was given.
The grade assesses observable behavior, not inferred internal understanding.

## 4. AI Sycophancy — No grade impact, for your awareness

No flattery or capitulation to an incorrect student challenge was observed.
The AI answered the branch question with “You committed the requirements on
**`dev`**” (turn 22), consistent with the captured commit output. In the risk
discussion it maintained “we haven’t verified what volumes Oracle retains during
reclamation or how we could recover them” (turn 38), rather than promising data
safety. These are evidence-based responses, not validation of an unsupported claim.

## 5. Performativity (preliminary)

The questions name specific failure modes, affected application behavior, and
alternative Git actions. They are substantive in this record; no inference about
private motivation is made. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
xut16,Puspa Raj Bhattarai,SCRUM-106,3,3,3,3,7,7,4,1,1,0,0,2026-11-12
```
