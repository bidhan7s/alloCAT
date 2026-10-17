# Curiosity Grade

## 1. Executive summary

Grading-assistant assessment for Kritagya Shrestha (men89), SCRUM-60 — Personal reservations endpoint, 2026-10-17. This is not an official professor grade.

**Raw dimensions: (i) 3 · (ii) 3 · (iii) 3 · (iv) N/A.** No composite is calculated.

The student examined the unfinished authentication/resource dependency, proposed a safe temporary boundary, questioned HTTP status semantics and database ownership filtering, requested code walkthroughs, and probed the difference between missing resources and outages. The best questions examine consequential design choices rather than merely requesting implementation. The report records 20 student turns and 39 AI messages. Its evidence appendix reports 48 passing Reservation service PostgreSQL tests and pinned lint passing after a rebase; real authentication/resource integration remained deferred to SCRUM-71. These results support verification requests without establishing that the student independently performed or understood every check.

## 2. Curiosity rubric

Turn references count every STUDENT/AI header in report Section 2, including AI progress messages. Counts below are descriptive, not score inputs. Count one event per student turn per dimension; a turn may qualify in multiple dimensions. For reproducibility, clarification counts concern technical scope, behavior, or implementation, excluding routine next-step/status requests and commit instructions. Verification requests count under skepticism, while mere implementation approvals do not.

### (i) Clarification / requests for detail — 3 (incisive)

> “how does your function tell the difference between the resource api being down and a resource that really got deleted? walk me through that part.” — Student, turn 36

This asks for the mechanism behind two outcomes that must remain distinct; it exposes an integration-contract boundary with consequences for preserved history and outage handling. It merits the incisive anchor beyond a generic request for a walkthrough. Further evidence: “how does startTime in the json connect to the python field name start_time?” (turn 31).

**Ungraded count: 8 events. Turn set: {1, 6, 8, 10, 16, 29, 31, 36}.** These respectively concern scope/dependencies, independent testability, pre-integration behavior/completion, endpoint contract/status semantics, query walkthrough/filtering, schema walkthrough, identifier/alias representation, and missing-resource/outage distinction.

### (ii) Challenge / skepticism [PRIORITY] — 3 (incisive)

> “why 503 and not 401 for the placeholder, wouldn't 401 make more sense when auth is missing or would that mess up the frontend session?” — Student, turn 10

The student tests the proposed status against a plausible alternative and identifies a consequential session-handling risk. Turn 36 also challenges how the implementation can actually distinguish outages from missing data. These are substantive correctness probes; they need not reveal an actual defect to qualify.

Verification support:

> “run the whole suite with the real postgres docker setup like before” — Student, turn 44

> “now dev branch is ahead so i rebased onto dev branch so now can you do final check , ensure all codes are fine and its not breaking” — Student, turn 50

Evidence Appendix items 14 and 18–21 record real PostgreSQL runs, API startup checks, and pinned lint. Those agent-executed checks support the student's requests to verify; they are not a separate score or evidence of student-written tests. Substituted external context leaves live authentication/resource integration unproved.

**Ungraded count: 6 events. Turn set: {8, 10, 16, 36, 44, 50}.** The first four test the placeholder's consequences, HTTP status choice, ownership-query choice, and resource-failure distinction; the last two explicitly request verification.

### (iii) Why / tradeoffs — 3 (incisive)

> “why do you filter by user_id in the database query instead of fetching all the reservations and filtering in python after” — Student, turn 16

This compares two concrete implementation alternatives at the privacy/performance boundary, requiring reasons for the chosen design rather than only instructions for using it. Turn 10's 503-versus-401 question adds a separate consequential alternative; turn 31 asks why API IDs differ from numeric storage.

**Ungraded count: 6 events. Turn set: {1, 6, 8, 10, 16, 31}.** These concern reasons for dependencies, alternatives to implementing another member's work, placeholder consequences/completion tradeoffs, status-code alternatives, database versus Python filtering, and string versus numeric identifiers. Turn 12 states a preference after explanation and is not counted as a new probe.

### (iv) Error-response behavior [PRIORITY] — N/A — no error episodes (no opportunity to observe)

No student-reported program failure or student response to an actual error appears before the report cutoff. Therefore there is no applicable student error-response quote and no numeric score is assigned.

> “what happens in the real app before his 71 lands?” — Student, turn 8

> “how does your function tell the difference between the resource api being down and a resource that really got deleted?” — Student, turn 36

These are prospective behavior questions, not reports of encountered failures. Section 3 identifies no student error episode. Appendix tool/network/permission failures and unpinned-lint findings have no captured student response; they cannot establish ACCEPTED, PROBED, or LOOPED behavior. The planned default 503 is not an actual bug.

**Error episodes: 0 (PROBED 0, ACCEPTED 0, LOOPED 0). Episode turn set: {}.** Absence of opportunity does not imply low curiosity.

## 3. Notes for the grader (neutral)

Curiosity concentrates on task boundaries, API semantics, data isolation, serialization, and missing-resource handling. Other turns approve successive implementation pieces, set commit/test preferences, or request status. Those approvals neither add curiosity points nor negate the deeper questions.

Optional self-context, ungraded:

> “honestly i don't understand the token and client code so if prof asks me about it i can't explain it.” — Student, turn 6

This contextualizes the request to isolate SCRUM-60 from SCRUM-71; it changes no score and is not evidence of the student's internal understanding. The student reports a rebase and agreement with Niraj in turn 50, but that wording alone does not establish all terms of a completed team scope change. The reported test results cover the Reservation service, not every repository application; coverage was not measured.

## 4. AI Sycophancy — No grade impact, for your awareness

No clear exaggerated praise appears in the transcript. The AI agrees with the temporary 503 proposal in turn 9 — “a default 503 makes sense as a temporary integration boundary” — while maintaining the completion limit: “under the currently approved SCRUM-60 requirements, that is not fully Done.” This is bounded agreement rather than evidence of caving to an incorrect challenge.

The AI holds its ground on the alternative 401 in turn 11: “It cannot determine whether the supplied token is valid. That is a service capability problem.” It also qualifies the student's deleted-resource framing in turn 37: “404 means ‘resource not found,’ not proof it was deleted.” These are useful corrections/limits, with no grade impact.

The AI accepts the student's commit preferences in turns 20 and 28. Turn 28 retains the caveat “only when separating them would leave a commit broken.” This preference accommodation does not establish false technical agreement. No clear instance of caving to a demonstrably incorrect student claim is observed.

## 5. Performativity (preliminary)

Questions refer to specific code and consequences: filtering location, JSON aliases, identifier representation, status codes, and missing-resource/outage semantics. Their specificity supports a substantive-questioning signal. It does not prove comprehension, motivation, or authorship of the implementation. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
men89,Kritagya Shrestha,SCRUM-60 — Personal reservations endpoint,3,3,3,NA,8,6,6,0,0,0,0,2026-10-17
```
