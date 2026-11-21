# SCRUM-110 deployed camera check-in verification

An iPhone user confirmed guided entry from My Reservations, a real room QR scan, explicit submission, and refreshed reservation status on the public demo. The user also reported wrong-room rejection, camera cleanup, and manual fallback after denying camera access. Public API checks verified rejection before start and after a booking became `NO_SHOW`. Both public catalog endpoints showed the same future interval become available after the worker released it.

## Test environment

| Item | Evidence |
| --- | --- |
| Test dates | Public preflight on November 20, 2026. Phone, API repeat, and database observations below are from November 21, 2026. Times are in America/Chicago (CST, UTC−06:00) unless marked UTC. |
| Phone | The user reported an **iPhone 14 Pro Max** running **iOS 26.6.1** and **Chrome 158.0.8127.35** over **Wi-Fi**. |
| Public HTTPS | The Mac reached the original tunnel login page with normal DNS and certificate validation and received HTTP 200. That HTML matched the running gateway's `index.html` byte for byte. After the tunnel restarted, the old hostname stopped resolving. The booking and check-in runs used the certificate-validated [replacement demo origin](https://suggestions-investigate-opinion-sufficient.trycloudflare.com/login), recovered from the running tunnel's logs. |
| Deployed application source | `892bc9b6d592268d631078370ee978455c3af16f`. The original release archive's checksum and embedded commit matched the release record. All 433 archived files matched the VM's release tree. The Reservation API and worker each matched all 54 archived runtime files checked. The gateway's nginx configuration matched. The running images had no source-revision label. The exact frontend build provenance remains unverified. [Release record](../docs/SCRUM-109-demo-deployment.md#release-decision) |

The release preflight recorded these running image IDs.

| Service | Docker image ID |
| --- | --- |
| Gateway | `sha256:cc0d8c7fe68e667cc34ab57bd8864301dc2c65c23b4d146f128c328214b0bacf` |
| Reservation API | `sha256:b4911104ad45f38e8a4f7502c3911f2551002a2f08c90ae1dde88d1f883cbc50` |
| Reservation worker | `sha256:d1957edfc2e80b9606b10fc2c8221ccc7f734286155ca5932794960cefcc8210` |

## Phone and operator evidence

The operator authenticated the existing fictional demo accounts through public HTTPS and created reservations 5–10 through the public booking API. Each booking returned HTTP 201 and was verified in the owner's reservation history. The administrator room-QR endpoint supplied the SVGs for the camera tests. Local decoding confirmed the room 1 and room 2 payloads as `room:1` and `room:2`.

### Reservation 6 valid scan and explicit confirmation

- **Phone report.** Scanning the matching `room:1` QR filled the editable field and stopped the camera. The user saw **Check-in recorded** only after pressing **Check in**. After refreshing My Reservations, the booking showed **Checked in**.
- **Database.** Reservation 6 belonged to `student@allocat-demo.example.com` (user 2) for Demo Group Study Room (room 1). It was `ACTIVE` with exactly one `QR` check-in row, ID 2. The saved timestamp was **12:01:29.064736 AM**, inside the stored window of **12:00 AM inclusive to 12:15 AM exclusive**.
- **API repeat.** At about 12:05 AM, the operator sent one repeat `POST /api/v1/reservations/6/check-in` with `qrPayload` set to `room:1` as the existing owner over certificate-validated public HTTPS. HTTP 200 returned `ACTIVE` and the exact original `checkedInAt`, `2026-11-21T06:01:29.064736Z`. Read-only snapshots before and after showed the same single check-in row and unchanged row values. This repeat was within the eligibility window.

### Reservation 7 wrong room and camera cleanup

- **Phone report.** For room 2, scanning `room:1` filled the field, stopped the camera, and displayed a wrong-room error. The user separately reported that **Cancel camera** and opening **My Reservations** each stopped the preview and the phone's camera indicator. The user did not press **Check in**.
- **Database and logs.** Reservation 7 belonged to user 3 for Demo Individual Study Room (room 2). At 12:31:21 AM it had zero check-in rows and was `NO_SHOW`. Through that observation, the retained gateway and Reservation API access logs covered the phone run and contained no `POST /api/v1/reservations/7/check-in`. Both logs contained the known reservation 6 check-in requests. The later operator API check below was separate from the phone run.

### Reservations 5 and 7 no-show processing

| Reservation | Evidence | Limit |
| --- | --- | --- |
| 5, room 1 | The user reported **No-show** on the phone. A public owner-history read returned `NO_SHOW` after the November 20 **10:45 PM** deadline. A later read confirmed the same history record after reservation 6 was created. | The exact processing time, allocation release, and availability of the released interval were not captured. |
| 7, room 2 | The database stored a **12:28 AM** deadline and marked `NO_SHOW` at **12:28:02.273192 AM**, about 2.27 seconds later. No check-in row was stored. The later read confirmed that the reservation and allocation 8 both recorded release at that same instant. | Availability was inspected retrospectively. The catalog requires a future start. |

### Operator API timing and released allocation

At about **1:51 AM on November 21**, the operator sent one matching-room check-in request per booking through public HTTPS with normal certificate validation. Each request used the stored owner's authenticated demo account. Read-only database snapshots showed the same full reservation row and **zero check-in rows before and after** for each booking.

| Booking and request | Exact HTTP response |
| --- | --- |
| Reservation 4, user 2, room 1. Sent `room:1` before its **November 23, 6:48 PM** start. The booking stayed `CONFIRMED`. | `409` `{"detail":{"code":"CHECKIN_NOT_STARTED","message":"The check-in window has not started.","fieldErrors":[]}}` |
| Reservation 7, user 3, room 2. Sent `room:2` after its **12:43 AM** end. The booking was already `NO_SHOW` and stayed in that state. | `409` `{"detail":{"code":"RESERVATION_NOT_CHECKIN_ELIGIBLE","message":"This reservation is not eligible for check-in.","fieldErrors":[]}}` |

Reservation 7 exercised the state rejection after no-show. The deadline-specific `CHECKIN_WINDOW_CLOSED` response for a first check-in while a booking is still `CONFIRMED` remains unverified on the deployment. These were API checks. The phone did not exercise either timing rejection. [Check-in API contract](scrum-67-room-check-in-api.md)

The operator checked room 2 for reservation 7's original **12:13–12:43 AM** interval. Allocation 8 was the only overlapping allocation at inspection. It was released, and no other reservation, offer, or queue hold overlapped the interval.

| Public availability endpoint | Result for the original interval |
| --- | --- |
| `GET /api/v1/resources` | `422` `{"detail":"startTime must not be in the past"}` |
| `GET /api/v1/resources/availability` | `422` `{"detail":"startTime must not be in the past"}` |
| `POST /api/v1/reservations/availability` (read-only) | `200`, room 2 `isAvailable: true` for `06:13–06:43 UTC`. |

Both catalog endpoints rejected the historical window. The Reservation API response confirms that the released interval had no blocking allocation at inspection. Reservation 9 below tested recovery through both catalog routes with a still-future interval.

### Reservation 8 permission denial, manual fallback, and phone repeat

- **Phone report.** The user denied camera access, typed `room:1`, and pressed **Check in**. The phone displayed **Check-in recorded**. The user later confirmed pressing **Check in** again.
- **Database.** Reservation 8 belonged to user 2 for room 1. At 1:35:13 AM it was `ACTIVE` with exactly one check-in row, ID 3. The stored `QR` timestamp was **1:28:16.840221 AM**, inside the stored **1:23 AM inclusive to 1:38 AM exclusive** window. The `QR` method is shared by scanning and typing. The phone report identifies how the user entered the payload.
- **Request logs.** The gateway and Reservation API recorded the same two `POST /api/v1/reservations/8/check-in` requests, at approximately **1:28:16.855 AM** and **1:28:19.016 AM**. Both returned HTTP 200. One stored row remained after the two successes. The entries were about **2.16 seconds apart**. The phone report and logs cover sequential resubmission. Concurrent rapid-tap behavior remains untested. The logs lack the request start times and durations needed to establish overlap.

The gateway and Reservation API evidence comes from retained container access logs. These logs show request paths and response status codes. They do not reveal QR input source, response bodies, or phone camera state. The Quick Tunnel container logs contained no per-request access entries. A request that stopped on the phone or before the gateway is outside this log evidence.

### Reservation 9 live catalog recovery after no-show

At **2:14:40.578 AM on November 21**, the public booking API returned **HTTP 201** for reservation 9. The original demo student `student@allocat-demo.example.com` had one of two booking slots in use. The 60-minute reservation for Demo Group Study Room (room 1) ran from **2:18 to 3:18 AM**, with its normal stored check-in deadline at **2:33 AM**. The operator left the booking unchecked.

Every HTTPS catalog request used normal certificate validation, `availableOnly=false`, and the same **2:45–3:00 AM CST** interval (`08:45–09:00 UTC`) inside the reservation and after its deadline. Each response contained exactly one matching room 1 item. Response observation times below are rounded to milliseconds.

| Phase | `GET /api/v1/resources` | `GET /api/v1/resources/availability` |
| --- | --- | --- |
| Before booking | **2:14:40.120 AM**, HTTP 200, `isAvailable: true` | **2:14:40.386 AM**, HTTP 200, `isAvailable: true` |
| After booking, before start | **2:14:41.755 AM**, HTTP 200, `isAvailable: false` | **2:14:41.962 AM**, HTTP 200, `isAvailable: false` |
| About 33 seconds before the deadline | **2:32:27.050 AM**, HTTP 200, `isAvailable: false` | **2:32:27.324 AM**, HTTP 200, `isAvailable: false` |
| After worker release | **2:33:08.125 AM**, HTTP 200, `isAvailable: true` | **2:33:08.483 AM**, HTTP 200, `isAvailable: true` |

The read-only database poll observed `CONFIRMED` with allocation 10 held at **2:33:01.161 AM**. At **2:33:07.941 AM**, the row was `NO_SHOW`, and the reservation and allocation both had a release timestamp of **2:33:02.323456 AM**, about **2.32 seconds after the stored deadline**. There were **zero check-in rows** and zero other unreleased allocations overlapping the test interval. Monitoring stopped on success, before the **2:36 AM** cutoff.

This test covers one room and one unclaimed interval on the deployed demo. The post-release catalog responses describe the same still-future slot. No check-in request was sent, so exact deadline rejection remains a separate check.

### Reservation 10 guided entry from My Reservations

- **Operator booking.** The public API returned HTTP 201 for the original demo student's 15-minute booking in Demo Group Study Room (room 1). Owner history confirmed the **3:09–3:24 AM** reservation and the **3:24 AM** stored check-in deadline on November 21.
- **User-reported phone evidence.** The user tapped **Check in** on reservation 10's card in **My Reservations**. The intended booking was preselected. The room, reserved time, and stored deadline appeared without entering a reservation ID. The user ended the check before scanning or submitting.

## Jira coverage

### SCRUM-110 task

The phone reports and operator checks cover each scenario explicitly listed in SCRUM-110. The [unverified follow-up checks](#unverified-follow-up-checks) track narrower timing and repeat scenarios.

| Jira check | Result |
| --- | --- |
| Guided check-in with a real camera and room QR over public HTTPS | **Covered.** Reservation 10's phone report verifies entry from My Reservations. Reservation 6's phone report and in-window database row cover the matching scan and explicit submission. |
| Permission denial and manual fallback | **Covered.** Reservation 8 phone report, HTTP success, and one in-window database row. The exact denial guidance shown on the phone was not captured. |
| Wrong-room rejection | **Covered on the phone.** Reservation 7 reported the field error. Neither service recorded a check-in POST during that phone run. |
| Cancellation and navigation cleanup | **Covered on the phone.** Reservation 7 covers explicit camera cancellation and in-app navigation to My Reservations. Document exit and navigation while permission is pending were not exercised on the phone. |
| Repeated success | **Covered.** Reservation 8 covers sequential phone resubmission with two HTTP 200 responses and one stored row. Reservation 6 covers exact timestamp preservation through a public API repeat. |
| Refreshed reservation status | **Covered on the phone.** Reservation 6 showed **Checked in** in My Reservations after refresh. |
| Invalid timing | **Covered by public API checks.** Reservation 4 returned `CHECKIN_NOT_STARTED` before start. Reservation 7 returned `RESERVATION_NOT_CHECKIN_ELIGIBLE` after it became `NO_SHOW`. Both retained zero check-in rows. |
| Login, booking, and no-show recovery over the public route | **Covered.** Public login and booking succeeded. Reservation 5 showed `NO_SHOW` on the phone and in the public API. Reservation 9 verified the normal worker's no-show transition and allocation release, zero check-in rows, and both public catalog endpoints changing from unavailable to available for the same still-future interval. |
| Device, browser, and tested release | **Covered.** The test environment records the user-reported device, OS, browser version, and network alongside the operator-verified deployed source revision. |

[SCRUM-110 Jira task](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-110)

### SCRUM-112 parent story

| Jira acceptance criterion | Evidence and remaining scope |
| --- | --- |
| My Reservations opens the owned booking and shows room, time, and deadline | **Covered by the reservation 10 phone report.** The card opened the intended booking with its room, reserved time, and deadline visible without entering a reservation ID. |
| Real camera scans and validates a static room QR, then asks for confirmation | Reservations 6 and 7 cover matching and wrong-room scans. The reservation 6 phone report records the separate confirmation step. |
| Denial or unsupported camera gives guidance and manual fallback | Reservation 8 covers denial and manual submission. The guidance text and a browser without camera support remain unverified in this deployed run. |
| Server rules for ownership, room, state, timing, repeats, and equipment | Reservation 6 verifies timestamp preservation. Reservation 4 verifies first-check-in rejection before start and reservation 7 verifies rejection in `NO_SHOW`. Exact deadline rejection, foreign-owner, wrong-room API rejection, and equipment behavior remain unverified on the deployment. Existing automated coverage documents those server cases. [Check-in test coverage](scrum-69-check-in-test-coverage.md) |
| Track cleanup, local media processing, and handling of QR URLs | Reservations 6 and 7 cover the reported stop behavior. The scanner code requests video without audio and decodes frames locally. The deployed phone run did not capture network evidence for media handling or exercise a QR containing a URL. [Scanner source](../frontend/src/features/reservations/CameraScanner.tsx) |
| Complete application runs on verified free public HTTPS with its APIs, worker, and persistent databases | TLS-validated public demo traffic, both database reads, and worker no-show processing were observed. The accepted setup uses a temporary tunnel and a trial-funded VM. Long-term free hosting is still open. [Deployment decision](../docs/SCRUM-109-demo-deployment.md#host-and-billing) |
| Real-device public flow and retained data across restart | The public phone camera flow was exercised. SCRUM-109 separately records retained data after a guest reboot and a phone seeing an existing booking after the tunnel restart. These camera test reservations were not checked across an application restart. [Deployment checks](../docs/SCRUM-109-demo-deployment.md#recorded-deployment-checks) · [Tunnel restart](../docs/SCRUM-109-demo-deployment.md#tunnel-restart-verification) |

[SCRUM-112 Jira story](https://cs3398-enceladus-f26.atlassian.net/browse/SCRUM-112)

## Unverified follow-up checks

- **Exact deadline-boundary rejection.** A deployed request returning `CHECKIN_WINDOW_CLOSED` at the stored deadline while the booking is still `CONFIRMED` remains unverified. Phone behavior before start and at the deadline also remains unverified.
- **Concurrent rapid tapping.** The observed phone repeat was sequential. An overlapping submission attempt while the first phone request is still pending remains unverified.
