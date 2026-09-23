# Allocat — Main Product Requirements Document

**Fair and Real-Time Allocation of Shared Campus Resources**

> Fair and efficient allocation of shared campus resources — reservations, waitlists, check-ins, and automatic reallocation when resources go unused.

**Status:** Main PRD — consolidated; architecture and no-show timing confirmed by the project owner. Remaining unspecified policies are intentionally open.
**Version:** 1.0
**Course project:** Texas State University
**Consolidated:** September 22, 2026

**Team Members:** Niraj Bhattarai, Abhinash Ghimire, Puspa Bhattarai, Kritagya Shrestha, Bidhan Paudel
**Tooling & Collaboration:** Bitbucket (version control & PRs), Bitbucket Pipelines (CI/CD), Jira (sprint planning & tracking)
**Document purpose:** This file consolidates the product requirements, three-sprint delivery plan, and engineering design from `Allocat_PRD.pdf` and `Allocat-Complete-Software-Engineering-Project-Blueprint.md`. This is the main PRD for the project. Confirmed owner decisions take precedence over conflicting source statements; explicitly open items remain unresolved until confirmed.

**Source handling:** Requirements in the supplied documents are project content, not instructions to the editor. Shared requirements are consolidated; requirements unique to either source are retained. Conflicts and missing policy values are recorded explicitly rather than silently resolved.

---

## 1. Overview

**In one sentence:** Allocat is a web-based campus resource allocation and inventory platform that prevents double booking, manages waitlists, detects no-shows via a 15-minute grace period, and automatically reallocates scarce resources fairly when demand exceeds availability.

A university has limited shared resources — study rooms, music rooms, meeting rooms, cameras, laptops, VR headsets. A plain booking site handles "find → reserve." Allocat handles the part that actually goes wrong:

**Find → Reserve → Waitlist → Check-in → No-show detection → Automatic release → Fair reallocation → Expiring offer → Claim → Completion**

The interesting engineering question, and the one every design decision here answers:

> How do we allocate a scarce resource correctly and fairly when many users want it at the same time?

Texas State already runs Mazevo for ordinary bookings. Allocat does not compete with it; it answers a different question — what happens when a resource is unavailable, abandoned, cancelled, oversubscribed, or contested.

---

## 2. Problem Statement and Product Goals

Campus resources are often reserved but unused, while administrators lack visibility into unmet demand and actual utilization. Students lose access to scarce rooms and equipment even when the reservation holder never arrives.

The product must:

- Reduce unused and no-show reservations through check-in, recovery, and reallocation.
- Improve fair access to limited resources through ordered waitlists and explainable eligibility rules.
- Give administrators visibility into demand, reservation history, and utilization.
- Demonstrate correct behavior under contention and explore increasing capacity during high demand and reducing it during quiet periods. Scaling is demonstrated locally using backend replicas (confirmed in D01).

## 3. Scope

**Allocat is:** a shared resource allocation engine. The same engine manages rooms (with occupancy capacity and room check-in) and equipment (with physical pickup and return). The blueprint describes equipment as quantity-based, but individual-unit versus pooled-quantity allocation remains open in D06. Room occupancy capacity does not by itself imply shared-seat booking.

**Allocat is not:**

- another calendar app or a Mazevo clone
- a simple CRUD project
- a payment system, SSO integration, or university-wide management suite
- a microservices experiment or AI/ML project

**Course constraints:** Sprint 1 uses simulated students, rooms, equipment, reservations, and availability, with no dependency on university production systems. Real campus data, university SSO, user-feedback work, and production deployment are future work beyond the three sprints. Cloud autoscaling and microservices are excluded from the course scope; the owner selected the blueprint’s modular monolith and local scaling demonstration (D01).

**Non-goals for this semester:** native mobile apps, Kubernetes, Kafka, machine learning, payment processing, university SSO, full Mazevo replacement/real integration. Redis and multi-instance scaling are optional extensions, added only when measured load justifies them.

**Stretch goals (post-semester):** rotating QR codes, geolocation check-in, calendar sync, demand prediction, native mobile app, multi-resource bundles.

---

## 4. Users and Roles

Two application roles are specified by the blueprint: **student** and **administrator**. The PDF’s “Staff/Administrator” persona is represented by the administrator role; a separate staff permission tier is not specified.

**Student:** discovers resources, checks availability, reserves, cancels, joins waitlists, receives and claims offers, checks in via QR, views history.

**Administrator:** creates/edits/disables resources, sets per-resource policies, records equipment pickup and return, views reservations, no-shows, demand, and utilization.

**System worker (not a human):** a background process that expires reservations, expires offers, advances waitlists, and sends notifications.

---

## 5. Three-Sprint Delivery Plan and Acceptance Criteria

This plan preserves the PDF’s five feature groups per sprint. Engineering controls described earlier apply when the relevant feature is delivered. All feature groups are required within the three-sprint course project with local scaling selected in D01. Policy values marked open are not approved defaults.

### Sprint 1 — Core Booking Foundation

**Goal:** A student signs in, browses and filters simulated campus resources, and creates a reservation without double booking.

| ID | Requirement | Acceptance criteria |
|---|---|---|
| S1-01 | Authentication and roles | Students and administrators can sign in. Unauthenticated users cannot reserve. Students cannot access admin-only endpoints or another student's private reservation data. Public registration cannot create an administrator. Resource-management UI is deferred. |
| S1-02 | Virtual resource catalog | Seeded rooms and equipment display name, type/category, location, features, and time-specific availability. Rooms display capacity; equipment omits capacity. |
| S1-03 | Search and filtering | Category, capacity, equipment-type, and availability filters narrow results correctly both individually and in combination. |
| S1-04 | Basic reservation | A student reserves an available resource for a selected interval. Concurrent overlapping requests for the same exclusive resource cannot both succeed. Adjacent intervals are allowed. |
| S1-05 | Virtual campus data generation | A single seed command supplies enough simulated users, rooms, equipment, reservations, and availability to exercise every Sprint 1 feature without university-system access. |

**Excluded this sprint:** Waitlists, check-in, automatic reallocation, notifications, admin UI, analytics, and autoscaling.

**Dependencies:** No external university systems. Reproducible seeded data and the application/database environment are sufficient.

**Exit criteria:** All Sprint 1 features work against seeded data, CI passes, and concurrent-reservation tests prove zero double bookings. The PDF refers to architecture test/coverage gates, but neither supplied file provides a numeric coverage threshold.

### Sprint 2 — Recovery and Real-Time Access

**Goal:** Recover unused reservations, let students claim resources, track equipment pickup and return, and keep students informed inside the app.

| ID | Requirement | Acceptance criteria |
|---|---|---|
| S2-01 | No-show recovery | An unchecked-in reservation loses its claim after the 15-minute grace period and its slot is released. Release occurs within 60 seconds after the 15-minute check-in deadline, with a distinct no-show outcome (D02). Exact boundary arbitration and subsequent terminal-state representation remain open. Worker retries cannot release or count the same no-show twice. |
| S2-02 | Waitlists and automatic allocation | Students can join a waitlist for an unavailable resource/time without duplicate active entries. Cancellation or no-show recovery selects the earliest eligible entry. The offer holds the slot until claimed, declined, or expired. Declined/expired offers advance to the next candidate. A claim creates exactly one reservation atomically; unauthorized users cannot claim another student's offer. Offer duration is open (D04). |
| S2-03 | QR check-in | A valid authenticated owner scanning the correct room QR within the check-in window becomes active and receives a recorded timestamp. Wrong-user, wrong-room, and late scans are rejected clearly. Repeated valid scans are idempotent. Simulated QR presentation and the deadline boundary are open (D02/D08). |
| S2-04 | Equipment checkout and return | Only administrators record physical pickup and confirmed return, with timestamps and a condition note on return. The item remains checked out until return. Return restores eligibility for availability subject to maintenance and other bookings. Return without pickup and double pickup are rejected; rooms cannot use this flow. |
| S2-05 | Notifications | Reservation confirmations, waitlist offers, and upcoming check-in-deadline reminders are sent and visible in the app. Sending failures retry asynchronously without rolling back reservations. |

**Excluded this sprint:** General administrator resource-management UI, utilization analytics, advanced fairness policies/caps, high-demand load handling, and autoscaling. The administrator pickup/return operation required by S2-04 is still included; the sources do not prescribe its UI.

**Dependencies:** Sprint 1 resource/reservation data; no-show recovery before its reallocation path; reliable lifecycle timestamps. Basic FIFO and eligibility are necessary for Sprint 2 even though broader fairness policies arrive in Sprint 3.

**Exit criteria:** Demonstrate recovery and an offer to the next eligible student after the check-in grace period. Release must complete within 60 seconds after the full 15-minute grace period (D02). Record the elapsed time from expiration to offer notification; its numeric target remains open.

### Sprint 3 — Administration, Fairness, and Scale

**Goal:** Administrators manage inventory and inspect demand; students receive suitable alternatives and fair access; the system proves correctness and performance under high demand.

| ID | Requirement | Acceptance criteria |
|---|---|---|
| S3-01 | Administrator resource management | Administrators add, edit, retire/disable, and set maintenance state for rooms/equipment. Maintenance resources are not reservable. Students cannot invoke these operations. Existing-booking handling is open (D09). |
| S3-02 | Utilization analytics | Administrators select a time range and view demand/utilization for a resource or category. Reported results match the underlying reservation/check-in/checkout data using an agreed formula (D09). |
| S3-03 | Flexible resource matching | When the requested resource is unavailable, suggested alternatives share its category and satisfy the student's stated capacity/features and requested availability. No suggestion fails a stated requirement. |
| S3-04 | Fairness policies | Enforce configured per-student caps for both direct bookings and offer claims, with a clear explanation when blocked. FIFO, eligibility, and repeated-no-show penalties remain explainable. Cap values, counting period, category variation, and penalty policy are open (D05). |
| S3-05 | High-demand handling and scaling | With 200 concurrent users browsing/booking, achieve listing p95 <300 ms and booking p95 <500 ms with zero overlapping confirmed bookings. Demonstrate increased backend capacity under sustained load and measurably reduced resource use in quiet periods. Use the confirmed modular monolith and local replica-scaling demo (D01); triggers and measurement method remain open in D11. |

**Excluded this sprint:** Real campus data integration, university SSO, and production deployment.

**Dependencies:** Analytics depends on reliable Sprint 2 check-in/checkout data; fairness depends on reservation history. Scaling uses the modular monolith selected in D01. The PDF’s microservice dependency is superseded.

**Exit criteria:** Administrators can inspect utilization for any supported category and the specified load targets pass. Complete the end-to-end recovery demo and the 1,000-request exclusive-slot contention experiment described above.

## 6. Core State Models

The vocabulary below is retained from the blueprint. These are separate entity lifecycles, not one interchangeable status field. Resource availability must also account for the requested time interval. The exact persistence model for resource states and no-show terminal states remains an open decision (D02/D10); it must preserve the distinction between no-shows and voluntary cancellations.

Explicit states, everywhere. No `isBooked = true/false`.

**Resource (conceptual availability/lifecycle sketch; persistence pending D10):** `AVAILABLE → RESERVED → IN_USE → AVAILABLE` · also `AVAILABLE → MAINTENANCE → AVAILABLE` and `RESERVED → NO_SHOW → AVAILABLE`

**Reservation (blueprint vocabulary; NO_SHOW → EXPIRED detail pending D02/D10):**

```text
CONFIRMED → AWAITING_CHECKIN → ACTIVE → COMPLETED
CONFIRMED → CANCELLED
AWAITING_CHECKIN → NO_SHOW → EXPIRED
```

**Waitlist entry:** `WAITING → OFFERED → CLAIMED` · `WAITING → OFFERED → OFFER_EXPIRED → next candidate` · `WAITING → CANCELLED`

**Offer:** `PENDING → CLAIMED` · `PENDING → EXPIRED → next candidate` · `PENDING → DECLINED → next candidate`

**Equipment custody (physical items):** `STORED → CHECKED_OUT → RETURNED` — tracked separately from room check-in; maintenance status and existing reservations are respected, and rooms can never enter this flow.

---

## 7. Key Flows

### Reservation (Sprint 1 foundation)

```text
Student → search/browse → choose date/time → GET availability → POST reservation
→ FastAPI validates → PostgreSQL exclusion constraint enforces atomicity
→ reservation created → confirmation
```

The database, not the frontend, is the final authority on conflicts.

### Check-in (Sprint 2)

The blueprint’s proposed room check-in mechanism uses a QR code encoding its check-in URL (`/checkin/room-512`). The backend verifies: authenticated user, reservation owner, correct room, inside the window (`start_time ≤ now ≤ start_time + 15 minutes`), not already checked in. Valid scan: `AWAITING_CHECKIN → ACTIVE`, timestamp recorded. Wrong room, wrong user, or late scan: rejected. Repeated scans are idempotent. The exact-deadline boundary must be reconciled with expiration under one atomic rule before implementation (D02); the source’s inclusive comparison is retained here as a proposal, not a settled race-resolution rule.

### Automatic no-show release (Sprint 2)

**Confirmed timing (D02):** Students have a full 15-minute check-in window from reservation start. An unchecked-in reservation is marked as a no-show and its slot released no later than 60 seconds after that deadline. This replaces the PDF’s exact-at-15-minute cancellation language and its ambiguous “within the 15-minute window” recovery metric. No-shows remain distinguishable from voluntary cancellations. Offer-notification latency is measured separately; no numeric notification target is yet specified.

After the check-in deadline at `start_time + 15 min`, if no check-in exists, the background worker marks the reservation `NO_SHOW` and releases its slot within 60 seconds. Database state changes and allocation must be coordinated so a retry or competing request cannot allocate the same capacity twice. The job is safe to rerun: an already-processed reservation is untouched.

### Waitlist and reallocation (Sprint 2)

```text
Resource full → student joins waitlist (ordered, no duplicate active entries)
Reservation cancelled / no-show → resource released
→ allocation: earliest eligible waitlist entry selected
→ expiring offer created (slot held) → notification
→ claimant accepts: one confirmed reservation created atomically
→ declined/expired: advance to the next candidate
```

A per-student reservation cap applies identically to direct bookings and claimed offers.

### Equipment pickup and return (Sprint 2)

An administrator records pickup (timestamp, item → `CHECKED_OUT`) and return (timestamp, condition note, item → available). Invalid transitions (return without pickup, double pickup) and non-admin callers are rejected.

---

### Notifications (Sprint 2)

Students must receive reservation confirmations, waitlist-offer notifications, and upcoming check-in-deadline reminders. Each type must be visible inside the app. Delivery is asynchronous and retryable; notification failure must not undo a valid reservation. Email or push delivery is not required by the supplied documents. Reminder lead time and delivery targets are open (D09).

### Equivalent-resource suggestions (Sprint 3)

When an exact requested resource is unavailable, suggest available alternatives in the same category that meet the student's stated capacity and feature requirements. Equipment omits room capacity. Suggestions must not silently reserve a different resource or bypass its reservation and fairness rules. Exact matching metadata and equipment-type equivalence need to be defined (D09).

### Administration and analytics (Sprint 3)

Administrators can add, edit, retire/disable resources, set maintenance state, configure supported policies, inspect reservations and no-shows, and view demand and utilization by resource and category for a selected time range. Maintenance resources must not be reservable. Analytics must reconcile with reservation, room check-in, and equipment checkout/return records. Utilization formulas and treatment of existing bookings when a resource is retired or put into maintenance remain open (D09).

## 8. Fairness Policy (MVP)

Sprint 2 establishes FIFO waitlists and basic eligibility; Sprint 3 adds configurable caps and no-show penalties. The PDF explicitly defers fairness policies until Sprint 3.

Keep it explainable. Users must be able to ask "why did Bob get the offer?" and get an answer.

**FIFO + eligibility + penalties:**

1. The student must be eligible for the resource.
2. Earlier waitlist entries get priority.
3. Repeated no-shows receive a temporary penalty.
4. Students past the per-student reservation cap are skipped.

No opaque scoring in v1; weights and scores are a later refinement only.

---

## 9. Concurrency and Correctness

**Problem 1 — double booking.** Two students reserve the same room at the same time. Check-then-insert in app code fails under concurrency. Solution: a database transaction plus a PostgreSQL exclusion constraint on (resource_id, time range). Exactly one transaction commits; the other receives a conflict.

**Problem 2 — claim race.** Concurrent requests try to claim one expiring offer. Validate the authenticated recipient and expiration deadline, then conditionally claim the pending offer and create the reservation within one transaction. Only one transition can succeed. The blueprint’s `UPDATE offers SET status='CLAIMED' WHERE id=… AND status='PENDING'` illustrates the state guard, but ownership, deadline, eligibility/cap checks, held capacity, and reservation creation are also required. Other students cannot claim a recipient-specific offer; concurrent valid retries by that recipient must not create duplicate reservations.

**Idempotency.** Retried requests (frozen Wi-Fi, double clicks) must act once. Critical mutations accept an idempotency key; unique constraints plus state checks make retries safe.

**Worker crash safety.** Every background job is retryable; rerunning an already-processed expiration or offer is a no-op.

---

## 10. Architecture

**Confirmed architecture (D01):** Use the blueprint’s modular monolith with a contained local scaling demonstration. This supersedes the PDF’s microservice-boundary dependency and cloud-autoscaling wording. Scaling replicas of one backend does not require splitting it into microservices.

**Modular monolith.** One backend, clean internal modules. Not microservices — five developers, one semester; the operational overhead solves a problem we don't have.

```text
              ┌─────────────────────────┐
              │      React Client       │
              │ (TypeScript + Tailwind) │
              └────────────┬────────────┘
                           │ HTTPS
                 ┌─────────┴─────────────┐
                 │   FastAPI backend     │
                 │  (modular monolith)   │
                 │  Auth / Users         │
                 │  Resources/Inventory  │
                 │  Booking/Allocation   │
                 │  Waitlist / Check-In  │
                 │  Notifications        │
                 │  Admin                │
                 └─────────┬─────────────┘
                           │ SQLAlchemy / Alembic
                       PostgreSQL
                           ↑
                 ┌─────────┴─────────┐
                 │ Background worker │
                 │ grace deadlines   │
                 │ offer expiry      │
                 │ notifications     │
                 └───────────────────┘
```

Clean module boundaries keep the door open to extracting a service later (notifications/worker first — its workload is bursty and retryable, unlike reservations). Optional later: Redis (caching, short-lived offers).

**Synchronous work** (user waits): login, search, reserve, cancel, join/leave waitlist, claim, check-in.
**Asynchronous work** (no user waiting): notifications, expirations, analytics computation — handled by the worker, retryable.

---

## 11. Technology Stack

| Technology | Purpose |
|---|---|
| React + TypeScript + Tailwind | Frontend |
| Python 3.12 + FastAPI | Backend REST API (modular monolith) |
| SQLAlchemy 2.x + Alembic | ORM and migrations |
| PostgreSQL | Database; range types + exclusion constraints enforce no-overlap at the DB level |
| Pytest | Backend unit/integration tests |
| Docker Compose | Reproducible local dev environment |
| Bitbucket + Bitbucket Pipelines | Source control, PRs, CI gates on every PR |
| Jira | Sprint backlog, stories, tracking |
| k6 | Load and contention testing |
| Postman | API exploration and contract checks |
| Redis (optional, later) | Caching, short-lived offers |

---

## 12. Database Design

This is the source blueprint’s schema sketch, not a complete migration specification. Catalog `features` and equipment type, retirement/disable state, configurable caps and penalty expiry, idempotency storage, and any quantity/unit inventory model must be added as required by the consolidated product scope. Their exact representation is not specified by the sources. See D05–D10.

```text
USERS                id, email, name, role(student|administrator), status, no_show_count, created_at
RESOURCES            id, name, category, location, capacity(rooms only), status,
                     requires_checkin, max_duration_minutes, checkin_grace_minutes(default 15), created_at
RESERVATIONS         id, user_id, resource_id, start_time, end_time, status,
                     checkin_deadline(start + 15 min), created_at, updated_at
WAITLIST_ENTRIES     id, user_id, resource_id, desired_start, desired_end, status, priority, created_at
OFFERS               id, waitlist_entry_id, resource_id, user_id, start_time, end_time, expires_at, status, created_at
CHECK_INS            id, reservation_id, user_id, resource_id, checked_in_at, method
EQUIPMENT_LOANS      id, reservation_id, resource_id, checked_out_by(admin), checked_out_at,
                     returned_at, condition_note, created_at
NOTIFICATIONS        id, user_id, type, message, status, created_at, sent_at
RESOURCE_POLICIES    id, category, max_duration, daily_limit, checkin_required,
                     grace_period_minutes(default 15), waitlist_enabled
```

**Relationships:** USER → RESERVATION → RESOURCE · USER → WAITLIST_ENTRY → RESOURCE · WAITLIST_ENTRY → OFFER · RESERVATION → CHECK_IN · RESERVATION → EQUIPMENT_LOAN (equipment only).

**The one rule that matters most:** two active reservations never overlap for the same exclusive resource. Enforced by a PostgreSQL exclusion constraint on `(resource_id, tstzrange(start_time, end_time))` — overlapping `2:00–3:00` vs `2:30–3:30` rejected by the database itself; adjacent `3:00–4:00` allowed.

**Indexes:** `reservations(resource_id, start_time)` · `reservations(user_id, start_time)` · `waitlist_entries(resource_id, status)` · `offers(user_id, status)` · `offers(expires_at)` · `notifications(user_id, status)` · `resources(category, status)`.

---

## 13. REST API Sketch

```text
Auth        POST /auth/register   POST /auth/login   GET /users/me
Resources   GET /resources        GET /resources/{id}   GET /resources/{id}/availability
            POST /resources       PATCH /resources/{id}            (admin)
Reservations POST /reservations   GET /reservations/{id}
            GET /users/me/reservations    DELETE /reservations/{id}
Waitlists   POST /waitlists       GET /users/me/waitlists   DELETE /waitlists/{id}
Offers      GET /users/me/offers  POST /offers/{id}/claim   POST /offers/{id}/decline
Check-in    POST /reservations/{id}/checkin
Equipment   POST /equipment/{id}/checkout   POST /equipment/{id}/return   (admin)
Admin       GET /admin/analytics  GET /admin/resources/{id}/utilization
```

The source API sketch does not yet define endpoints for in-app notification retrieval, equivalent-resource suggestions, waitlist position display, policy management, or all analytics filters. Their contracts must be added before implementing those features.

### Contracts to lock before coding

Across the team, agree on: entity names, reservation/waitlist/offer/resource state names, endpoint names, JSON shapes, error codes, auth format. One status vocabulary everywhere — `CONFIRMED`, not `BOOKED` in one module and `RESERVED` in another. One error response shape for the whole API.

---

## 14. Failure Modes

| Failure | Response |
|---|---|
| Database slow | Connection pooling, the indexes above, slow-query monitoring; pause expensive analytics first |
| Notification sending fails | Never roll back a valid reservation; retry asynchronously |
| Worker crashes | Jobs are idempotent; restart and reprocess safely |
| Redis down (if adopted) | Core booking and authoritative offer holds remain correct in PostgreSQL; optional caching/acceleration may degrade |
| Duplicate request | Idempotency keys + unique constraints |
| Two users edit the same resource | Transactions, locking, optimistic versioning where needed |

---

## 15. Security, Privacy, Abuse

- **Auth:** email + password registration, JWT session tokens. Public registration cannot create an administrator account; role changes never come from the client.
- **Authz:** server-side role check on every admin endpoint; a student gets 403, not a hidden button.
- **Privacy:** store only what the product needs — name, email, role, history. No student IDs, addresses, or government data.
- **Abuse prevention:** per-student reservation cap, rate limiting on booking endpoints, no-show penalties, admin suspension.

---

## 16. Testing Strategy

- **Unit (Pytest):** validation rules, state transitions, fairness ordering, expiration logic.
- **Integration (Pytest + PostgreSQL):** API + real DB — create reservation → row exists → availability changes.
- **Concurrency (Pytest + k6):** the suite that proves the product: 100 / 500 / 1,000 simultaneous requests against one resource → exactly one success, zero double bookings.
- **Failure tests:** kill and restart the worker, slow the DB artificially, fail notification sends — recovery must be automatic and duplicate-free.
- CI gates every PR: lint, typecheck, and the test suite must pass in Bitbucket Pipelines.

---

## 17. Performance and Load

**Targets (stated in the blueprint; companion story not supplied):** k6 scenario with 200 concurrent users browsing and booking; p95 under 300 ms for resource listing, under 500 ms for booking; zero overlapping confirmed bookings. A local demonstration shows the backend scaling replicas up under sustained load and down during quiet periods, with measurable reduction in resource use. Production/cloud autoscaling is not required.

**Signature experiment:** 1,000 concurrent users hit one room for one slot. Expected result: 1 success, 999 conflicts, 0 double bookings. Measure throughput, p50/p95/p99, lock time, error rate.

**Second experiment:** one reservation, 100 waitlisted students, simulated no-show — measure the time from expiration to offer notification.

**Third experiment:** availability reads, PostgreSQL alone vs PostgreSQL + Redis — Redis earns its place with numbers or not at all.

**Where load actually breaks first (expected order):** DB connection pool → contention on popular resources → availability queries → notification bursts. Responses: short transactions, indexes, queued notifications, rate limiting, caching repeated reads.

---

## 18. Team Ownership (Current)

Current work areas from the blueprint are listed below. The referenced companion story assignments were not supplied. Team-name differences between the sources are pending D03: the PDF uses “Abinash Ghimire” and “Puspa raj Bhattarai”; the blueprint uses “Abhinash Ghimire” and “Puspa Bhattarai”.

| Member | Focus |
|---|---|
| Niraj Bhattarai | Authentication & accounts |
| Puspa Bhattarai | Roles & permissions |
| Abhinash Ghimire | Resource catalog & data |
| Bidhan Paudel | Search & filtering |
| Kritagya Shrestha | Reservations & conflict prevention |

Sprint 2 and 3 ownership gets assigned when each sprint starts.

---

## 19. Definition of Success

By the final presentation, the system demonstrates:

```text
Discover → reserve → conflicting reservation impossible → waitlist →
check-in window enforced (15 min) → no-show auto-released →
offer to next in line → offer expires and advances →
exactly one winner under concurrent claims →
admin manages resources → analytics visible →
1,000-user load test: 1 success, 0 double bookings
```

The final demo tells that story live: Alice books room 512, never shows; Bob is offered, doesn't respond; Charlie claims it; then 1,000 simulated users attack one room and exactly one wins. That demo proves the architecture, not just the screens.

---

## 20. Risks

1. **Concurrency correctness** (highest): a system that sometimes double-books is broken. Database constraints, transactions, and concurrency tests come before polish.
2. **Scope creep**: build one generalized engine, demo with rooms + equipment. Not five products.
3. **The scaling demo** adds operational complexity beyond a single backend instance — it stays a contained local demonstration, not production infrastructure (no Kubernetes, no service split).
4. **"Why not just use the existing system?"**: the answer is the waitlist, automatic reallocation, and no-show recovery demo — if those aren't prominent in the presentation, the project reads as a plain booking site.


## 21. Decisions and Open Requirements

The following register separates source conflicts from requirements whose values were never specified. The project owner approved leaving unspecified policies explicitly open. Implementation must resolve the relevant item before depending on it. D01 and the principal timing rule in D02 are confirmed; other details remain open.

| ID | Topic | Source difference or missing detail | Proposed treatment / question |
|---|---|---|---|
| D01 | Architecture and scaling | PDF: microservice boundaries and cloud autoscaling. Blueprint: modular monolith, Docker Compose, contained local scaling demo, no Kubernetes or service split. | **Confirmed:** Blueprint architecture and local replica-scaling demo, retaining performance and quiet-period resource-reduction evidence. Cloud autoscaling and microservices are not course deliverables. |
| D02 | No-show deadline and status | PDF: cancelled exactly at 15 minutes and offered within the 15-minute window. Blueprint: full 15-minute grace, NO_SHOW/EXPIRED, small worker tolerance. Blueprint also permits check-in at the exact deadline, which races expiration. | **Confirmed:** Full 15-minute grace, release within the following 60 seconds, and distinct no-show status. **Open details:** Exact-deadline arbitration, notification latency target, and whether NO_SHOW is retained or followed by EXPIRED with a preserved no-show reason. |
| D03 | Team names | Abinash/Abhinash Ghimire; Puspa raj/Puspa Bhattarai. | **Open:** No spelling correction was supplied. Retain blueprint names provisionally and record both variants here for later confirmation. |
| D04 | Offer policy | Neither source specifies the offer duration or what happens when its slot ends before an offer can be claimed. | Define offer TTL, applicable remaining-slot duration, and a minimum useful booking length. Never assume a value. |
| D05 | Fairness configuration | Caps, counting period, category variation, eligibility, no-show threshold, penalty duration, and treatment of skipped waitlist entries are unspecified. | Define these values and whether penalties block eligibility or change priority. Explainable FIFO is the baseline; do not invent a weighted score. |
| D06 | Equipment inventory and no-shows | Blueprint calls equipment quantity-based, but its resource schema and exclusion rule describe one exclusive resource. Equipment pickup is separate from room check-in. | Decide individual physical-unit reservations versus pooled quantities; define pickup deadline/no-show recovery, late returns, and impact on later reservations. A room-style exclusion constraint alone does not implement pooled inventory. |
| D07 | Reallocation after slot start | A claim after the original no-show deadline would otherwise inherit an expired check-in window. Desired waitlist intervals may only partially overlap the released slot. | Define remaining-slot start/end, a fresh claim/pickup deadline if applicable, overlap eligibility, and behavior when an eligible queue competes with a new direct booking. |
| D08 | Simulated QR check-in | PDF explicitly asks whether a physical QR is necessary or simulated/virtual check-in is acceptable. Blueprint uses a static room QR; rotating QR and geolocation are stretch goals. | Confirm how the course demo presents room QR codes. Do not claim static QR proves physical presence. |
| D09 | Product detail needed before feature implementation | Notification reminder lead time, analytics numerator/denominator, actual-use interpretation for rooms, matching metadata, and maintenance/retirement handling are unspecified. | Agree definitions and fixtures before implementing their acceptance tests. In-app notifications are required; other channels remain unspecified. |
| D10 | State and persistence contracts | Resource diagram mixes lifecycle/availability with reservation-derived states; database sketch omits several product fields. Offers must hold capacity, but a reservations-only exclusion constraint does not cover separate offer rows. | Define resource operational state separately from time-based availability, reservation blocking states, terminal no-show handling, and a transactionally enforced hold model covering offers and bookings. Keep PostgreSQL authoritative. |
| D11 | Load-test and scaling protocol | Trigger thresholds, test duration, environment, scale-down measure, and processing tolerances are not specified. PDF asks schedule versus real-time load. | Define reproducible load scenarios, scaling triggers, test hardware, and before/after resource measurements. The 1,000-request experiment must use distinct valid requests eligible for the same exclusive slot so auth/rate limits do not distort expected conflicts. |
| D12 | Missing project references | Companion sprint-stories and separate architecture/coverage material referenced by the sources were not supplied. | Treat this file's sprint plan and engineering sections as the consolidated supplied evidence. Reconcile any later-provided story tasks without assuming their contents. |

## 22. Source Coverage and Consolidation Notes

| Source material | Preserved in this PRD |
|---|---|
| PDF overview, problem, goals, users, constraints, and success metrics (pp. 1–2) | Overview, product goals, scope, roles, sprint exit criteria, and success/performance requirements. |
| PDF Sprint 1 features, acceptance criteria, exclusions, and dependencies (pp. 2–3) | S1-01 through S1-05 and Sprint 1 exit criteria. |
| PDF Sprint 2 features, acceptance criteria, exclusions, and dependencies (pp. 3–4) | S2-01 through S2-05, notification flow, recovery and equipment requirements. Timing conflict retained in D02. |
| PDF Sprint 3 features, acceptance criteria, exclusions, and dependencies (pp. 5–6) | S3-01 through S3-05, matching and analytics flows. Architecture conflict retained in D01. |
| PDF open questions (p. 6) | Scaling triggers (D11), fairness values (D05), and simulated QR check-in (D08). |
| Blueprint sections 1–7 | Overview, scope, roles, entity states, key flows, fairness, and concurrency/idempotency. |
| Blueprint sections 8–13 | Architecture, stack, schema/relationships/indexes, API sketch, failure handling, security/privacy/abuse. |
| Blueprint sections 14–18 | Testing, CI, load experiments, ownership, final demonstration, and risks. |

**Interpretive clarifications introduced during consolidation:** Requirement IDs, traceability, explicit open-decision labels, and warnings about unresolved data/state contracts are editorial additions. The 60-second release tolerance is an owner-approved reconciliation, not a value supplied by either source. The owner also confirmed the modular monolith/local scaling choice and preservation of unspecified policies as open decisions. No policy threshold, cloud platform, offer TTL, or utilization formula has been silently selected.
