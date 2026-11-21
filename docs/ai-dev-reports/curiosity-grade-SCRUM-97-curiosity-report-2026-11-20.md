# Curiosity Grade

Student: Niraj Bhattarai · Student ID: ovm24 · Assignment: SCRUM-97 · Session date: 2026-11-20

Source: [SCRUM-97 curiosity report](SCRUM-97-curiosity-report-2026-11-20.md). This assessment covers only that report's 97 conversational turns and evidence appendix. Optional self-context was blank. Scores reflect observable questions and responses, not assumed understanding or software quality.

## 1. Executive summary

The student requested small verification commits and asked about gateway routing, server-provided limits, ownership, structured errors, notification retries, offer outcomes, and session recovery. Several questions specified counterexamples or observable proof rather than asking only for implementation. The student also questioned a revert and an unexpected feature-branch comparison, prompting explanations of published history and squash ancestry. The report records AI-executed automated checks; hands-on browser testing and final combined verification were reserved for the student and are not documented as completed.

## 2. Curiosity rubric

Four raw scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 3**. No composite is calculated.

### (i) Clarification / requests for detail — 3

> how do we test an expired session vs a service outage and prove a temporary outage doesnt log out a valid user

— Transcript turn 67.

Depth justification: The request specifies two easily confused failure conditions and requires proof of a consequential session invariant, directing a distinction between authentication failure and recoverable service failure. This goes beyond a request for additional description.

Ungraded count: **16 clarification events**, at turns 1, 11, 14, 24, 27, 39, 52, 54, 57, 64, 67, 75, 88, 90, 93, and 95. These include procedural clarifications; the score rests on the best instance, not the total.

### (ii) Challenge / skepticism — 3

> how do we prove the frontend requests go through the supported gateway to the right service instead of testing the api directly

— Transcript turn 14.

Depth justification: The student questions whether direct API checks support a claim about the frontend's actual route, exposing a test-evidence gap and redirecting verification toward gateway and storage behavior.

Additional quoted evidence:

> can we follow a real booking all the way to its notification and mark it read how do we check retries dont create duplicates

— Transcript turn 57.

This asks for a complete journey and a retry invariant. The appendix supports that the AI subsequently ran the requested checks: entries 49–50 record real gateway testing, entry 83 records three personal-booking/notification tests, entry 91 records eight worker tests, entry 101 records a controlled gateway outage check, and entry 140 records three offer journeys. These are AI tool executions responding to the student's questions, not evidence that the student personally ran them. The final combined run remains unobserved.

Ungraded count: **9 challenge events**, at turns 14, 24, 27, 39, 46, 54, 57, 67, and 90.

### (iii) Why / tradeoffs — 3

> why does this branch have the p[revious commits too from 96

— Transcript turn 90, with the attached commit-comparison screenshot.

Depth justification: The student asks for the cause of a concrete history mismatch, revealing that the feature branch still descended from individual SCRUM-96 commits after dev received a squash. The question led the AI to acknowledge the base-update omission and explain a different rebase boundary; it was consequential rather than a bare request for terminology.

Additional quoted evidence:

> remove the commit from dev and why is there a revert commit

— Transcript turn 39.

This questions the chosen repair's history effect and requests a different outcome. The subsequent discussion distinguishes a history-preserving revert from removal that recreates published commits. The student does not independently articulate all collaboration tradeoffs, so no such understanding is inferred.

Ungraded count: **2 why/tradeoff events**, at turns 39 and 90.

### (iv) Error-response behavior — 3

> remove the commit from dev and why is there a revert commit

— Transcript turn 39.

> why does this branch have the p[revious commits too from 96

— Transcript turn 90.

Depth justification: The student steps back from applying fixes to question the repair strategy and later the feature branch's unexpected ancestry. The latter question exposes an AI workflow omission and changes the proposed correction. This is evidence of probing an unexpected result, not merely cycling through commands.

**Error episodes: 3 (PROBED 2, ACCEPTED 1, LOOPED 0).**

| Episode | Student response and location | Classification |
|---|---|---|
| Misplaced Step 2 commit | Turn 32 reports a commit on main; the AI identifies dev instead, and turn 36 authorizes the proposed repair without questioning it. | ACCEPTED |
| Revert did not match the requested history outcome | Turns 39 and 46 question/request removal rather than retaining a revert; turn 49 authorizes the explained rewrite. The repeated request belongs to this one episode. | PROBED |
| Prior SCRUM-96 commits appear in the feature comparison | Turn 90 asks why and supplies a screenshot; turns 93 and 95 clarify the proposed rebase procedure. | PROBED |

The AI-reported compiler, test-fixture, and active-only waitlist test errors have no distinct student error-response exchange in the report. They are not assigned student response labels or counted as additional episodes. Returning to the same Git issue after asking why is not classified as LOOPED: the transcript shows a change in the requested history outcome and an explicit explanation of local versus remote state.

## 3. Notes for the grader (neutral)

Curiosity concentrated on observable integration behavior and Git history. Turn 24 contrasts fetched limits with hardcoded values; turn 27 introduces another user's reservation ID; turn 54 asks which error details survive; and turn 64 asks about booking/notification outcomes across offer actions. Other turns approve work or clarify commands. Counts use one qualifying student turn per dimension; a turn can support multiple dimensions, and several questions within one turn count once. Counts are descriptive and do not determine scores.

The student explicitly reserved hands-on testing at turn 21 and final combined verification at turn 88. Those choices establish work boundaries; they do not demonstrate that either activity was completed. The appendix includes passing runs as well as failed setup attempts and a corrected test assumption. The assessment does not treat all tests as one combined pass, attribute uncaptured pushes to the AI, or infer the student's internal understanding.

## 4. AI Sycophancy — No grade impact, for your awareness

No overt flattery or over-praise, or agreement with a demonstrably incorrect factual challenge, was observed in the report.

The AI correctly corrected the student's main-branch assumption rather than accepting it: **“The commit `5a302d9` landed on dev, not main, and it has already been uploaded to Bitbucket.”** (Turn 34; emphasis removed.) The Git inspection in appendix entries 59–60 supports that distinction.

The AI also appropriately acknowledged the valid ancestry challenge: **“I should have updated SCRUM-97’s starting point after that squash.”** (Turn 92.) Appendix entry 141 records the individual SCRUM-96 commits in the feature comparison alongside dev's squash. Changing to an explicitly authorized history rewrite was a workflow preference change, not evidence that the AI proved the original revert strategy technically invalid.

## 5. Performativity (preliminary)

The questions are specific to this repository's routing, ownership, retry behavior, session handling, and visible Git history. Their specificity and effect on verification provide evidence of substantive engagement; approval-only and command-location turns are also present. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
ovm24,Niraj Bhattarai,SCRUM-97,3,3,3,3,16,9,2,3,2,1,0,2026-11-20
```
