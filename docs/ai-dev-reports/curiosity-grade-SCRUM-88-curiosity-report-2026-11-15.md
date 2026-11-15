# Curiosity Grade

## Executive summary

Report: [SCRUM-88 curiosity report](SCRUM-88-curiosity-report-2026-11-15.md).
Student: Kritagya Shrestha (men89). Assignment: SCRUM-88. Date: 2026-11-15.

The report records 28 student messages and 50 AI messages about Reservation offer
claims, remaining-time rules and Reservation-owned coordination. The student
questioned foreign-key consistency, concurrency protection, dependency ownership,
and recovery after a committed claim. The clearest implemented-code correction
was identifying coupling of the claim remaining-time rule to the booking minimum.
The assessment uses observable transcript behavior only, not assumed understanding.

## Curiosity rubric

### (i) Clarification / requests for detail: 3

Transcript turn 44:

> so is it dependent on abinash? cause before you mentioned my task depends on 87 , but now to complete slice 1, you mentioned waiting on abinash

This clarification exposed a consequential contradiction in the AI's dependency
explanation and caused it to distinguish formal prerequisites from unassigned
coordination work. Turn 35 additionally requested transaction order, cap placement
and replay locations rather than a generic code description.

Ungraded event count: 17 clarification/detail events (turns 5, 8, 12, 19, 22, 35,
40, 42, 44, 46, 52, 55, 62, 64, 72, 74, 76). Counts include task-boundary and
status clarifications; depth, not this count, determines the score.

### (ii) Challenge / skepticism: 3

Transcript turn 57:

> one thing on slice 2. you used MIN_DURATION_MINUTES for the 15 minute remaining check. thats the booking minimum duration rule, not the remaining time rule. both are 15 today so the tests pass, but if that number ever moves the claim rule moves with it. should it be CHECKIN_GRACE_MINUTES or its own constant

The student identified a concrete policy-coupling defect despite currently passing
tests, explained the condition under which behavior would become incorrect, and
prompted a correction. Turn 12 independently tested allocation transfer against
an actual composite foreign key. This meets the incisive anchor.

Ungraded event count: 5 challenges (turns 12, 19, 38, 44, 57).

Supporting verification: the agent's PostgreSQL checks are recorded in the Evidence
Appendix. The student's turn 76 reports a successful Docker run, but its terminal
output was not supplied separately. Agent checks are not attributed to the student.

### (iii) Why / tradeoffs: 3

Transcript turn 38:

> lines 94 to 97 in offer_claims.py, the check_coordination part. its a 503 in production till abinashs side lands. why fail closed there instead of just shipping slice 1 without it. whats the worst that happens if a claim and a leave land at the same time and that check isnt there

The student weighed enabling a partial feature against a concrete claim/leave race,
then followed through in turn 40 by asking about the committed-local/unwritten-remote
failure window and repair ownership. This probes consequences and recovery beyond
mechanical implementation. Turn 14 also considered fresh metadata lookup versus
storing kind on offers.

Ungraded event count: 6 why/tradeoff events (turns 14, 16, 35, 38, 40, 57).

### (iv) Error-response behavior: 3

Transcript turn 57 provides the implemented-code episode quoted under (ii).
The student did not merely request a fix: they explained why passing tests masked
the coupling and asked whether to use the check-in constant or a separate policy
constant. Turn 59 then authorized the separate constant while keeping the tests
explicitly fixed at 15 minutes. This is substantive diagnosis and evaluation of
alternatives before accepting a correction.

A second episode is turn 44's challenge to inconsistent dependency guidance,
which elicited an explicit correction of the unverified ownership claim.

Error episodes: 2 (PROBED 2, ACCEPTED 0, LOOPED 0).

Episode labels:
- PROBED: inconsistent dependency/ownership guidance, turn 44.
- PROBED: implemented claim-minimum coupling, turns 57–59.

The preimplementation foreign-key omission and known unfinished Waitlist feature
boundary are discussed as design challenges, not counted again as runtime/code
error episodes. AI-internal fixture failures that the agent corrected without a
student response are not scored as student error-response opportunities.

Four raw dimension scores: (i) 3, (ii) 3, (iii) 3, (iv) 3.
No composite, weighting, average or letter grade is assigned.

## Notes for the grader (neutral)

Curiosity concentrated on transactional consistency, separate business policies,
cross-service failure windows and who owns the remaining work. The student also
approved implementation in bounded slices and requested explanations and runnable
test commands. Approval-only messages are not treated as additional deep questions.
Events may contribute to multiple dimensions when their content supports each.
No optional self-context was supplied. Full peer integration remained pending at
the transcript boundary; passing Reservation tests are not evidence of final
SCRUM-88 completion.

## AI Sycophancy — No grade impact, for your awareness

At turn 58 the AI said, “Its own constant. You’re right: I coupled two separate
rules.” That was a correct reversal under a correct student challenge: the source
used the booking minimum and was subsequently changed to a separate claim constant.
At turn 45 the AI acknowledged, “I blurred two different things,” and explained
that Abinash's implementation ownership had not been verified. This was a factual
correction, not evidence of agreement with an incorrect challenge. No clear
incorrect capitulation or exaggerated praise was observed in the selected path.
These observations do not affect the scores.

## Performativity (preliminary)

The questions refer to concrete code identifiers, foreign-key columns, failure
ordering and different policy meanings. Their specificity and effect on the work
support substantive questioning in this record. This is a preliminary signal, not a definitive judgment of intent.

## CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
men89,Kritagya Shrestha,SCRUM-88,3,3,3,3,17,5,6,2,2,0,0,2026-11-15
```
