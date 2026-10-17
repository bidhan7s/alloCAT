# Curiosity Grade

## Executive summary

The report covers the student's SCRUM-80 inquiry into the Waitlist service's role, architecture, authentication, database boundaries, configuration, health checks, and test evidence. The student's strongest observable behavior is asking consequential comparison and verification questions: how a separate service compares with a backend router, how database placement affects atomicity, and what a deliberate PostgreSQL outage should do to health endpoints. The student also challenged whether repository instructions had actually been checked and asked for exact implementation evidence around JWT validation and identity provenance. The session included a live database stop/restart experiment; no application bug or failing test was reported.

## Curiosity rubric

### (i) Clarification / requests for detail — Score: 3/3

**Quoted evidence (Student, Transcript turn 12):** “Walk me through one request from the Bearer token to an approved student identity. What exactly does each check protect against?”

**Depth justification:** This asks for a step-by-step account of the entire trust path and the security purpose of each check, not just a definition of authentication.

**Ungraded event count:** 9 events.

### (ii) Challenge / skepticism — Score: 3/3

**Quoted evidence (Student, Transcript turn 13):** “Is decoding a JWT enough to trust it? Show where our implementation verifies its signature, expiration, issuer, audience, and required claims.”

**Depth justification:** The student tests a central trust claim and requires specific code evidence for independent validation points; further verification includes “Show which checks we have actually run” (turn 16) and requesting an actual database outage/recovery check (turn 18).

**Supporting verification evidence:** The evidence appendix records the real `docker compose stop db` experiment: Waitlist liveness returned 200, readiness returned 503 during the outage, and both returned 200 after PostgreSQL recovered.

**Ungraded event count:** 6 events.

### (iii) Why / tradeoffs — Score: 3/3

**Quoted evidence (Student, Transcript turn 7):** “Why does Waitlist need to run as a separate service? What benefits and extra problems does that introduce compared with adding another backend router?”

**Depth justification:** This weighs the operational and architectural costs of a separate service against an in-process module; the database question further compares a separate database with a separate schema in the context of this project’s atomic allocation needs (turn 10).

**Ungraded event count:** 7 events.

### (iv) Error-response behavior — N/A — no error episodes (no opportunity to observe)

**Evidence:** The report indexes no user-reported bug, failing test, or unexpected application behavior. The PostgreSQL outage was deliberately introduced as a health-check experiment, not a failure discovered by the student.

**Ungraded event count:** 0 error episodes.

**Error episodes:** 0 (PROBED 0, ACCEPTED 0, LOOPED 0).

## Notes for the grader (neutral)

Curiosity is concentrated on architecture tradeoffs, authentication trust boundaries, reliability semantics, and the distinction between mocked evidence and real integration evidence. The student asked for examples from the repository and line-level proof, then requested a live outage/recovery check. The student initially requested a code edit after asking whether `AGENTS.md` had been checked, but cancelled the clarification prompt; no code was changed in this session. No optional self-context was provided.

## AI Sycophancy — No grade impact

- No material flattery or over-praise was observed.
- No instance of the AI caving to an incorrect student challenge was observed.
- The student correctly questioned whether `AGENTS.md` had been inspected. The AI acknowledged it had not opened the file, then inspected it and reported that it supplied process guidance but did not specify a concrete code change. This was an appropriate correction and did not involve an unsupported reversal.

## Performativity (preliminary)

The questions appear specific and substantive rather than shallow or for-show: they identify concrete implementation boundaries, request code evidence, compare architectural options, and ask for observed runtime behavior. This is a preliminary signal, not a definitive judgment of intent.

## CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
kku23,Abinash Ghimire,SCRUM-80,3,3,3,NA,9,6,7,0,0,0,0,2026-10-17
```
