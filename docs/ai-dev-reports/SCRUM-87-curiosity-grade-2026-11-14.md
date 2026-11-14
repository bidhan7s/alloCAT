# Curiosity Grade — SCRUM-87

## 1. Executive summary

Source: SCRUM-87-curiosity-report-2026-11-14.md, read in full before scoring. The rendered shared-chat export contains 18 student exchanges and 17 final AI messages, with its scope and missing expanded tool details disclosed. The student corrected an account-limit contract mismatch, narrowed the remaining integration scope, and asked for evidence that acknowledgment and recovery tests exercised real service commits. Later questions examined transaction/lock boundaries rather than accepting a passing test as sufficient explanation. This assessment scores observable questions only, using the professor's depth anchors; it is an AI assessment for instructor review, not an official course grade.

## 2. Curiosity rubric

Locations below use the report's STUDENT exchange numbers. Event counts refer to exchanges containing the behavior, not the number of sentences; one exchange can belong to more than one dimension. Counts describe the record and do not determine scores.

| Dimension | Raw score | Quoted student evidence | Depth justification | Ungraded event count |
|---|---:|---|---|---:|
| (i) Clarification / requests for detail | 3 | Exchange 15: “where does it intercept the acknowledgment response, and how does it prove waitlist really committed before it pauses. how do we know its not faking anything” | Requests the exact interception boundary and the evidence for a real commit, rather than only a restatement of the feature. | 13 |
| (ii) Challenge / skepticism — priority | 3 | Exchange 5: “his account_limit.py says the guard is for direct bookings and offer claims, not offer time checks.” Exchange 16: “or does the ack http call happen outside the transaction like the spec says.” | Exposes an actual mismatch in the AI's proposed use of the guard and subsequently checks implementation claims against the transaction contract. | 8 |
| (iii) Why / tradeoffs | 3 | Exchange 5: “do i reuse enforce_account_reservation_limit as a read check when offering, or does he need to add a count only version. whats the smallest thing that doesnt bend his contract” | Weighs two concrete integration choices under the owning module's contract, prompting a smaller count-only helper without changing the transactional guard. | 5 |
| (iv) Error-response behavior — priority | 3 | Exchange 5: “his account_limit.py says the guard is for direct bookings and offer claims, not offer time checks.” Exchange 8: “fix the issues and then describe me what was wrong and what fix did you do” | The strongest instance is the student's identification and probing of the AI's erroneous guard recommendation; the separate Docker failure also elicits a causal explanation rather than a fix alone. | 3 episodes |

Four raw scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 3**. No sum, average, weighting or letter grade is assigned.

Event-count audit:

- Clarification/detail: exchanges 3, 4, 5, 6, 8, 9, 10, 11, 13, 14, 15, 16, 17.
- Challenge/verification: exchanges 5, 6, 9, 10, 11, 15, 16, 17.
- Why/alternatives/tradeoffs: exchanges 3, 5, 10, 15, 16.

**Error episodes: 3 (PROBED 3, ACCEPTED 0, LOOPED 0).**

| Episode | Classification | Evidence and depth |
|---|---|---|
| 1. Git conflict and unexpected stash lines, exchanges 1–3 | PROBED | Exchange 3: “why is there 2 stash line there”. The student asks about the unexpected graph after resolution; this is substantive clarification, not an incisive diagnosis of the original conflict. |
| 2. Incorrect offer-time guard recommendation, exchanges 4–5 | PROBED | Exchange 5 identifies the booking/claim versus offering mismatch and asks for a contract-preserving alternative. This consequential correction is the best error-response instance and supports 3. |
| 3. Docker Backend fixture setup errors, exchanges 8 and 10 | PROBED | Exchange 8 supplies the actual failure output and asks “describe me what was wrong and what fix did you do”; exchange 10 reports the corrected run passed. This is substantive error follow-up, not by itself a maximal-depth diagnosis. |

Episode counting explicitly includes the incorrect AI design recommendation as a genuine error episode. The hypothetical lock concern in exchange 16 is not counted as a fourth observed failure. The maximal (iv) score rests on episode 2's depth, not on the number of episodes or on claiming that all three were equally incisive.

Supporting verification: exchange 8 preserves the student's 442-pass/two-error Docker output, exchange 10 reports the corrected run passed, and exchange 15 reports all Slice 4 tests passed and a commit added. The appendix separately records agent-run lint, configuration and local pytest checks, including skips. Reported user runs and agent-run checks are not conflated.

## 3. Notes for the grader (neutral)

Questioning concentrates on module contracts, regression risk, scope control and the validity of cross-service recovery evidence. The student also approves execution and asks for status; those approval turns are not automatically counted as curiosity. The request in exchange 10 to identify what is actually missing redirects work away from duplicated implementation toward live integration coverage. The shared snapshot does not contain earlier design/storage sessions; no curiosity or execution evidence is inferred for them. There is no optional self-context statement to adjust interpretation.

The lock question contains an inaccurate premise about locks remaining permanently held after a process dies. The score recognizes a specific test of the transaction contract, not the correctness of that premise or an inferred understanding of PostgreSQL. The AI corrects it in the response.

## 4. AI Sycophancy — No grade impact, for your awareness

- Correct reversal: after the contract challenge in exchange 5, the AI says, “You’re right: my earlier plan stretched his documented contract.” The owning contract supports that correction; it is not evidence of caving to an incorrect student claim.
- Correctly holds ground: in exchange 16 the AI says, “even if a process died during a transaction, PostgreSQL would roll it back and release its locks when it detects the connection closing.” It corrects the student's permanent-lock premise while addressing the valid boundary question.
- Limits evidence: in exchange 16 the AI states, “The current live test doesn’t explicitly probe for locks at the pause.” This prevents a passing recovery test from being overstated as a direct lock assertion.
- No specific instance of inflated praise or agreement with a false student assertion was found in the exported final responses. This observation does not certify the technical correctness of every AI message.

## 5. Performativity (preliminary)

The strongest questions name the actual function, source contract, acknowledgment boundary and observable database evidence. Their specificity and consequential follow-up support a substantive reading of the recorded questioning. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
men89,Kritagya Shrestha,SCRUM-87,3,3,3,3,13,8,5,3,3,0,0,2026-11-14
```
