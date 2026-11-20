# Curiosity Grade — SCRUM-90

## Executive summary

The student worked through a pending-offer API, Waitlist page actions, integration checks, test failures, and commit ordering. Their questions repeatedly examined timing, queue state, UI locking, and whether failures came from their own changes. This is an assessment of the visible chat only.

## Curiosity rubric

| Dimension | Score | Evidence and depth | Events |
|---|---:|---|---:|
| (i) Clarification / requests for detail | 3 | “where do the offer details live cause my waitlists page only shows me status offeredand position” (student 4) asks for the missing data path before implementation. Later the student asks what the code and Git commits do. | 11 |
| (ii) Challenge / skepticism | 3 | “you said B got skipped with cap reached, i checked queue processing and the skipped attempt keeps the operation processing so the next pass picks the next entry” (student 30). The student checked code against the AI's earlier explanation and narrowed the actual reason for queue exhaustion. | 6 |
| (iii) Why / tradeoffs | 3 | “if it does is the timer even needed or is checking expiresAt on the page enough” (student 13) tests whether a proposed timer adds value after the peer closure behavior changed. The clock comparison in students 9–10 and page-wide guard question in 19–20 also examine design tradeoffs. | 7 |
| (iv) Error-response behavior | 3 | “what are the reasons that failed, is it because of my scrum? or those came in from someones merge and so do i fix them if its because of me” (student 23), followed by “so again 3 of the test failed so what is the reason behind this” for the worker failure (student 35). The student sought causes and ownership before accepting a fix. | 4 episodes |

Raw scores: **(i) 3  (ii) 3  (iii) 3  (iv) 3**. These are separate rubric dimensions, with no composite.

Error episodes: **4 (PROBED 4, ACCEPTED 0, LOOPED 0)**. The queue behavior, Vitest failures, Pytest mock failures, and CI consequence each prompted a causal follow-up. Counts describe the visible transcript; they do not determine the scores. The student's claim that their later local check passed is in the transcript, but its terminal output was not captured here.

## Notes for the grader (neutral)

Questions concentrated around cross-service timing, queue state, UI concurrency, failure attribution, and preserving a buildable commit history. The student approved implementation slices after asking for explanations and requested commands to verify the result locally. Student ID `men89` was inferred from the project's required Git email and should be checked before submission.

## AI Sycophancy — No grade impact, for your awareness

The student challenged the AI's queue explanation after checking queue processing (student 30). The visible AI response accepted the narrower condition that the operation exhausted because there were no remaining eligible entries at that point. This was a correction supported by the student's code check. No clear instance of the AI agreeing with an incorrect student challenge is established by this transcript.

## Performativity (preliminary)

The questions identify concrete code paths, timing boundaries, failed assertions, and ownership consequences. *This is a preliminary signal, not a definitive judgment of intent.*

```csv
student_id,student_name,assignment,dim_i,dim_ii,dim_iii,dim_iv,events_i,events_ii,events_iii,err_episodes,probed,accepted,looped,date
men89,Kritagya Shrestha,SCRUM-90,3,3,3,3,11,6,7,4,4,0,0,2026-11-20
```

