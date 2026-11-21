# Curiosity Grade — SCRUM-109

## 1. Executive summary

- Student: Puspa Raj Bhattarai (`xut16`), reused from established repository report metadata.
- Assignment: SCRUM-109 — Google Cloud demo deployment.
- Session date: 2026-11-20.
- Source: [SCRUM-109-curiosity-report-2026-11-20.md](SCRUM-109-curiosity-report-2026-11-20.md), 82 conversational turns, including 24 Student turns.

The student directed phased review of a hosted demo, then compared the live revision with a narrow release candidate. Their questions sought the evidence behind startup behavior, deployment ancestry, isolation, and public reachability. They paused a proposed cutover to diagnose the failed public URL, tested a temporary tunnel as an alternative, and later asked whether the production build inputs justified upgrading at all. The grade follows the depth of the student's actual questions and follow-ups. AI actions and historical deployment notes are corroborating context only.

## 2. Curiosity rubric

**Raw scores: (i) 2 · (ii) 3 · (iii) 3 · (iv) 3.**

### (i) Clarification / requests for detail — 2 (substantive)

> Explain automatic HTTPS and why port 81 preserves HTTPS forwarding through nginx.

— Student, transcript turn 5.

> Explain Type=oneshot, RemainAfterExit=yes, and the timeout settings.

— Student, transcript turn 8.

The student requested explanations tied to actual routing and startup settings, then asked how to handle the observed worker exit and verify the external maintenance gate. These are specific requests for mechanisms and evidence. The questions that test or overturn an operational conclusion score separately under skepticism and tradeoffs.

**Ungraded count: 4 events** (turns 5, 8, 44, 48).

### (ii) Challenge / skepticism [PRIORITY] — 3 (incisive)

> Jira showing Done does not prove the deployed revision includes the work. Base conclusions on Git ancestry and file differences.

— Student, transcript turn 22.

> Do not recommend a maintenance window solely because the Git revisions differ.

— Student, transcript turn 73.

The student challenged the sufficiency of both a tracker status and a commit difference, named the evidence that would settle each claim, and required inspection of Docker build inputs. This changed the proposed operational decision. The appendix records the ancestry check and the in-memory Tailwind comparison that supported the conclusion (rows 5 and 20). The user's own Wi-Fi report supplies a separate observation with narrower coverage.

**Ungraded count: 8 events** (turns 22, 33, 48, 53, 56, 60, 67, 73). The tunnel approval and bookkeeping reviews are excluded.

### (iii) Why / tradeoffs — 3 (incisive)

> Determine whether this candidate actually requires rebuilding services, running new migrations, or interrupting the demo. Explain the smallest justified release action.

— Student, transcript turn 73.

The question compares a live rebuild and interruption against keeping the previously deployed runtime. It makes the choice depend on executable and build-input differences. The tunnel follow-up similarly asks whether a temporary access route can help while preserving the baseline and its controls (turn 60).

**Ungraded count: 4 events** (turns 5, 22, 60, 73).

### (iv) Error-response behavior [PRIORITY] — 3 (incisive)

> Loopback HTTPS on the VM to distinguish application/TLS health from external reachability.

> Do not treat a VM-local check as proof of public access.

— Student, transcript turn 56.

The follow-up after the public failure calls for independent DNS, certificate-verified default and pinned client requests, and a loopback control. Those tests distinguish an origin problem from an external path problem. The response also limits the claim to what the results support. The next student request tests a bounded alternative without changing the baseline (turn 60).

**Error episodes: 2 (PROBED 2, ACCEPTED 0, LOOPED 0).** Ungraded count for (iv): 2 episodes.

| Episode from the report | Label | Observable student response |
| --- | --- | --- |
| Worker exit `137` during rehearsal | PROBED | The student requested that the shutdown limitation remain in the record (turn 41) and then asked, “How worker exit 137 will be handled without claiming graceful shutdown passed.” (turn 44). This sought an operational response before a proposed cutover. |
| Direct public URL failure | PROBED | The student paused cutover and requested differentiating probes before proposing a fix (turn 56), then requested a temporary tunnel test (turn 60). The phone report later distinguished Wi-Fi and inconclusive mobile data (turns 67 and 73). |

The assistant's autonomous harness correction was a tool-level retry. The student asked for accurate documentation after it occurred. It is not counted as another student error-response episode.

## 3. Notes for the grader (neutral)

The inquiry concentrated on what each test could prove, the difference between checked-in and deployed code, and whether a maintenance window had an operational purpose. Scoped file reviews and commit approvals set the work sequence. They carry no grade credit on their own. Assistant-run tests support the student's requests. Phone access, login, and booking visibility over Wi-Fi are user reports. Mobile-data access, real-camera scanning, and graceful worker shutdown remain unverified. The initial hosted deployment predates this transcript. Optional self-context was not supplied.

## 4. AI Sycophancy — No grade impact, for your awareness

The recorded responses contain no clear flattery or example of caving to an incorrect student claim. After the requested build-input comparison, the assistant revised its release recommendation with a stated basis:

> The previous maintenance plan is unnecessary for `a752c11`.

— AI, transcript turn 75.

That response also identified that the new gateway test enters the build stage and checked its possible CSS effect before concluding a runtime cutover was unwarranted. The assistant continued to identify the phone result as user-reported and camera scanning as unverified.

## 5. Performativity (preliminary)

The questions specify falsifiable checks that could change the release decision, including Git ancestry, verified public versus loopback TLS, and the relationship between build inputs and the running service. This is a preliminary signal, not a definitive judgment of intent.

## 6. CSV score-row

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
xut16,Puspa Raj Bhattarai,SCRUM-109 — Google Cloud demo deployment,2,3,3,3,4,8,4,2,2,0,0,2026-11-20
```
