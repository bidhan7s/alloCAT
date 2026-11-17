# Curiosity Grade — SCRUM-108

## 1. Executive summary

- Student: Puspa Raj Bhattarai (`xut16`), reused from prior report metadata.
- Assignment: SCRUM-108 — Scan room QR codes with the device camera.
- Session date: 2026-11-17.
- Source: [SCRUM-108-curiosity-report-2026-11-17.md](SCRUM-108-curiosity-report-2026-11-17.md), 59 recorded conversational turns, including 17 student turns.

The student requested a scanner, selected-booking form integration, scoped local reviews, and browser verification. Their questions examined pending permission cancellation, simulated versus physical camera evidence, rejection before a POST, and a late-scan race during manual submission. They asked for diagnostic evidence after a partial smoke test and requested a fresh booking to verify the complete scan-to-confirmation path. The AI corrected its initial playback-failure interpretation after observing successful startup and decoding. Assessment below concerns observable questions and follow-ups, not assumed understanding or the amount of code produced.

## 2. Curiosity rubric

**Four raw scores: (i) 2 · (ii) 3 · (iii) 3 · (iv) 3.** No composite, weighting, or letter grade is calculated.

### (i) Clarification / requests for detail — 2 (substantive)

> If I click Cancel while the browser is still asking for camera permission, what happens if I click Allow afterward? Which test checks that the camera still gets turned off

— Student, transcript turn 14.

This asks for an explanation of a concrete asynchronous lifecycle and identifies the test that supports it. Along with asking where manual text flows (turn 1), it goes beyond asking for a restatement; the strongest correctness challenges are assessed separately below. **Ungraded count: 5 events**, turns 1, 14, 33, 37, and the `/change` clarification in 46. The brevity request at turn 35 is not counted as another technical event.

### (ii) Challenge / skepticism [PRIORITY] — 3 (incisive)

> If the camera stays on, stop it when a valid submission starts so a late scan can’t change the QR value while the request is pending.

— Student, transcript turn 23.

The student supplied a consequential interleaving absent from the initial integration: camera running, correct manual text submitted, then a late scan. The AI confirmed that the camera stayed on and could invalidate the pending response (turn 25), and added a focused regression. This tests correctness and redirects the implementation rather than merely requesting more code.

> Then verify that the request sends the exact scanned value, My Reservations shows **Checked in**, and the database contains exactly one check-in for that booking.

— Student, transcript turn 53.

Supporting evidence: appendix rows 15–16 show the regression and 66 passing affected tests; rows 34–37 show prerecorded decoding, no request before confirmation, the exact `room:7` payload, displayed status, and exactly one database check-in. **Ungraded count: 6 events**, turns 14, 23, 37, 39, 46, and 53. Ordinary stage/commit approvals and repeated test instructions are not counted separately.

### (iii) Why / tradeoffs — 3 (incisive)

> If we use a simulated camera for the smoke test, what does that actually prove? What would I still need to try with my phone camera?

— Student, transcript turn 33.

This probes the evidentiary tradeoff between reproducible simulation and physical-device verification. It asks where a test claim stops being justified, a distinction that later mattered when manual input and an accessibility label were initially treated as camera evidence. Turn 46 operationalizes the alternative by requiring separate-session prerecorded input and explicit labeling of real versus simulated checks. This score does not imply that the student compared decoder implementations or independently tested phone optics. **Ungraded count: 2 events**, the decoder-choice explanation request in turn 2 and the simulation/phone comparison in turn 33; the later operational follow-up is counted under skepticism rather than as an additional tradeoff event.

### (iv) Error-response behavior [PRIORITY] — 3 (incisive)

> Reproduce “Unable to play media” and capture the browser error so we can tell whether the problem is camera access, video playback, or the test setup.

— Student, transcript turn 46.

The student asks for discriminating evidence and alternative explanations instead of accepting the AI’s partial smoke-test diagnosis. Subsequent observation showed that the accessibility text also appeared with working prerecorded decoding, and physical startup reached scanning state after time was allowed. The AI reversed the unsupported failure claim. The late-scan request in turn 23 is another concrete investigation that led to a verified behavior change.

**Error episodes: 4 (PROBED 3, ACCEPTED 1, LOOPED 0).** Counts describe visible responses; the depth of the investigation determines the score.

| Episode from report Section 3 | Label | Observable response |
|---|---|---|
| 1. Broader auth/localStorage suite failures and stalled run | ACCEPTED | After the AI reported the limited result in turns 9–10, the student proceeded to stage the scoped scanner files at turn 11, without probing that broader failure. This describes proceeding with a known verification limit; it does not establish that a fix occurred or that the failure was pre-existing. |
| 2. Camera remains active during manual submission | PROBED | Turn 23 specifies the interleaving and its consequence, asks the AI to check it, and requires regression coverage. |
| 3. Partial camera smoke test and premature playback-failure interpretation | PROBED | Turn 46 asks for reproduction, browser-error capture, competing explanations, and a separate prerecorded-feed route. Treating the connected setup and playback investigation as one episode avoids counting every tool failure as a separate student response. |
| 4. Stray `/change` row in the report | PROBED | Turn 46 explicitly asks what the row meant; turn 47 distinguishes manual input from a scan. |

Autonomous compiler/test iteration failures before the AI returned control are supporting implementation history, not additional ACCEPTED or LOOPED student episodes. There is no evidence that the student repeatedly applied those internal fixes. **Ungraded count for (iv): 4 observable-response episodes.**

## 3. Notes for the grader (neutral)

Curiosity concentrated on asynchronous races and the limits of verification evidence. Stage/commit turns controlled scope and review timing; those are not themselves proof of technical inquiry. Agent-run tests and browser/database actions support the student’s requests but are not independent evidence that the student personally executed them. No physical QR scan or phone-camera readability result was captured. The full-suite auth failures were not diagnosed by an unchanged-branch comparison. Name/ID provenance is stated in the report; optional self-context was not supplied and does not affect grading.

## 4. AI Sycophancy — No grade impact, for your awareness

No clear flattery or caving to an incorrect student challenge is observed. The AI did make an unsupported inference about playback, which is a reliability issue rather than evidence of sycophancy. Under the student’s diagnostic follow-up, it corrected the claim:

> This also corrected an earlier diagnosis: “Unable to play media” appears in Chrome’s accessibility tree even while the simulated video plays and decodes. That text alone is not a browser playback error.

— AI, transcript turn 49.

The AI’s later statement, “My earlier failure diagnosis was premature” (turn 52), appropriately reverses the claim in response to evidence. It did not turn the simulated feed result into a claim of physical-phone QR readability.

## 5. Performativity (preliminary)

The questioning is specific to the implementation and observed failures: permission resolution after cancellation, a late scan while a request is pending, no-POST evidence, playback-versus-capture diagnosis, and exactly one persisted check-in. These are substantive prompts with observable consequences rather than generic requests for reassurance. **This is a preliminary signal, not a definitive judgment of intent.** This note has no grade impact.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
xut16,Puspa Raj Bhattarai,SCRUM-108 — Scan room QR codes with the device camera,2,3,3,3,5,6,2,4,3,1,0,2026-11-17
```
