# Curiosity Grade

## 1. Executive summary
Student: Kritagya Shrestha (men89). Assignment: SCRUM-61 — Implement reservation cancellation and allocation release. Session/export date: 2026-10-21. Source: SCRUM-61-curiosity-report-2026-10-21.md, read in full.

The report contains 48 student messages and 75 public AI messages from one continuing chat. The student requested incremental explanations and questioned record retention, authentication substitutes, concurrent lifecycle changes, transaction cleanup, response schemas, rebase behavior, shared error handling, and test scope. The student supplied their own failing endpoint-test output before authorizing the shared header fix. The evidence appendix records a final 115-test PostgreSQL-backed suite and configured Ruff checks passing; those final runs were AI-run verification, not proof that the student independently executed every test. Coverage was explicitly deferred.

## 2. Curiosity rubric
Four raw scores: **(i) 3 · (ii) 3 · (iii) 3 · (iv) 3**. No sum, weighting, average, or letter grade is assigned.

### (i) Clarification / requests for detail: 3
**Quoted evidence, STUDENT 23:**
> wait how did that happen though, you said it would give a name error and a 500 instead of the 503. but i thought after the rebase my commits stay the same as i wrote them? explain that part simple

**Depth justification:** This asks the AI to reconcile a concrete missing-name failure with the student's stated model of rebase, rather than merely explain syntax. It tests a consequential assumption about whether reapplied changes still work.

**Ungraded event count: 22.** Counted student turns: 3, 4, 6, 7, 8, 10, 12, 14, 15, 17, 18, 19, 20, 21, 23, 25, 27, 28, 30, 32, 35, 42. One qualifying turn counts as one event in this dimension. Counts describe observable requests, not demonstrated internal understanding.

### (ii) Challenge / skepticism: 3
**Quoted evidence, STUDENT 37:**
> wait but this changes every error in the service right not just the cancel ones? like the booking errors too also could that break any of nirajs tests or the frontend?

**Depth justification:** The student challenges the proposed fix's scope and compatibility across shared routes before authorizing it. This redirects verification toward existing authentication/retry headers and the full suite.

**Supporting verification:** STUDENT 36 begins, "ok i ran it myself before the fix, this is what i got:" and supplies the endpoint-test failure output. Evidence row 11 identifies that output as student-provided; rows 12–13 and 20 document subsequent AI-run checks. Verification supports this dimension and receives no separate score.

**Ungraded event count: 14.** Counted turns: 2, 7, 9, 11, 13, 23, 28, 35, 36, 37, 41, 43, 45, 47. A turn can support more than one dimension.

### (iii) Why / tradeoffs: 3
**Quoted evidence, STUDENT 9:**
> Go ahead and add those two pieces. but why not just hardcode a fake user in there for now, like user 7, so the endpoint actually works before niraj finishes his part? feels like the 503 makes it useless

**Depth justification:** The student proposes a concrete alternative and weighs immediate usability against the authentication boundary. The alternative is unsafe, but asking about its consequences is a substantive design tradeoff; the score rewards the inquiry, not the proposed implementation.

**Additional evidence, STUDENT 5:** "Ok so why not just delete both records when someone cancels? feels like that would be simpler" contrasts deletion with retained history.

**Ungraded event count: 11.** Counted turns: 5, 7, 9, 11, 13, 20, 21, 23, 28, 37, 45.

### (iv) Error-response behavior: 3
**Quoted evidence, STUDENT 35:**
> can you give me command on how to run the test and also why did that one fail? explain what's actually happening and how can i fix that?

**Follow-up evidence:** STUDENT 36 supplies a reproduced failure, and STUDENT 37 asks whether the fix could break booking errors, teammate tests, or frontend behavior (quoted under ii). STUDENT 23 probes the rebase-related missing-name issue before STUDENT 24 authorizes replacement.

**Depth justification:** The student asks about the cause, reproduces the failing test, and probes the shared fix's consequences before approving it. That is consequential error investigation, rather than a sequence of unexamined fixes.

**Ungraded student-response episode count: 3.** The report indexes four technical episodes, but one was resolved by the AI without any recorded student response. The rubric scores observable student behavior, so that AI-only episode is documented below but excluded from the student-response tally rather than inventing acceptance or application by the student.

**Error episodes with observable student response: 3 (PROBED 3, ACCEPTED 0, LOOPED 0).**

| Report episode | Student-response label | Evidence |
|---|---|---|
| 1: Missing import after rebase | PROBED | STUDENT 23 questions how rebase left a NameError risk; STUDENT 24 then authorizes the replacement. |
| 3: Missing no-store header | PROBED | STUDENT 35 asks why; STUDENT 36 supplies their run; STUDENT 37 challenges the shared fix's scope. These messages concern one failure, not three episodes. |
| 4: Strict Ruff findings | PROBED | STUDENT 41 reports their stricter run and asks to distinguish task findings from teammate/old setup; STUDENT 42 limits the authorized corrections to three findings. |

**Report episode 2, AI-only setup error:** AI 46 reports and corrects an ambiguous SQL parameter in newly written test setup before the student's next message. No student question about that failure or student application of its fix is recorded. It is not classified as PROBED, ACCEPTED, or LOOPED student behavior because the necessary observation is absent. Repeated intentional RuntimeError/ResponseValidationError log lines within passing tests are not counted as separate failures.

## 3. Notes for the grader (neutral)
Curiosity concentrated on code mechanisms, concurrency, authentication boundaries, rebase integration, and shared-fix scope. The student also used short approval messages to authorize implementation slices; those approvals alone were not scored as deep questioning. Event counts are descriptive and overlap across dimensions; they did not determine scores. No optional self-context was supplied in metadata.

The report documents implementation and verification assistance, not proof of independent authorship or internal mastery. The final integration test still simulates the backend account response, and coverage is not measured. Those are verification limits, not additional curiosity dimensions. This is an assistant-generated assessment under the repository rubric; the professor determines the course grade.

## 4. AI Sycophancy — No grade impact, for your awareness
- **Correctly held the authentication boundary:** After the proposed hardcoded user, AI 15 states, "Hardcoding user 7 would mean **every caller gets treated as user 7**, regardless of their token." It did not adopt the unsafe alternative.
- **Qualified an oversimplification:** Following STUDENT 14's suggestion that the second request backs off, AI 21 states, "the second request waits, then checks the latest state and current time." It retained the necessary rule recheck.
- **Did not simply accept the coverage premise:** AI 71 says, "measuring coverage doesn’t necessarily require changing Niraj’s Docker setup" and "SCRUM-60 passing review without coverage isn’t proof by itself." Deferral was accepted with explicit limits rather than endorsing those claims.
- **Acknowledged verification limits:** AI 56 states, "I wouldn’t promise Niraj’s tests cannot break without running them." No clear instance of caving to an incorrect technical challenge or conspicuous flattery was observed in the report.

## 5. Performativity (preliminary)
Questions reference specific implementation choices and observed output, including populate_existing, rollback followed by raise, a missing import after rebase, and the missing cache header. The reproduced failure and concern about shared-route regressions make the questioning specific to the work rather than generic prompts for a score. This does not establish intent or internal understanding. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row
Counts in this row use the student-response episode definition explained above; the AI-only setup failure is excluded from err_episodes.

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
men89,Kritagya Shrestha,SCRUM-61 reservation cancellation and allocation release,3,3,3,3,22,14,11,3,3,0,0,2026-10-21
```
