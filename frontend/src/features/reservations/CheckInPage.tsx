import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";

import { useAuth } from "../auth/context";
import { checkInReservation, type ReservationCheckedIn } from "./api";

type Field = "reservationId" | "qrPayload";
type Feedback = { result?: ReservationCheckedIn; error?: string; field?: Field; focus: boolean };

export function CheckInPage() {
  const { user, status } = useAuth();
  return status === "authenticated" && user
    ? <CheckInForm key={`${user.id}:${user.role}`} />
    : null;
}

function CheckInForm() {
  const { request } = useAuth();
  const [reservationId, setReservationId] = useState("");
  const [qrPayload, setQrPayload] = useState("");
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const submitting = useRef(false);
  const revision = useRef(0);
  const mounted = useRef(false);
  const reservationInput = useRef<HTMLInputElement>(null);
  const qrInput = useRef<HTMLInputElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  const stopTracking = useRef<(() => void) | null>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      revision.current += 1;
      stopTracking.current?.();
    };
  }, []);

  useLayoutEffect(() => {
    if (!feedback?.focus) return;
    if (feedback.field === "reservationId") reservationInput.current?.focus();
    else if (feedback.field === "qrPayload") qrInput.current?.focus();
    else summary.current?.focus();
  }, [feedback]);

  function clearFeedback() {
    revision.current += 1;
    setFeedback(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    clearFeedback();
    // Compare decimal strings without converting bigint IDs to JavaScript numbers.
    if (!/^[1-9]\d{0,18}$/.test(reservationId)
      || (reservationId.length === 19 && reservationId > "9223372036854775807")) {
      setFeedback({ error: "Enter a reservation ID from 1 to 9223372036854775807.", field: "reservationId", focus: true });
      return;
    }
    if (!qrPayload || qrPayload.length > 24) {
      setFeedback({ error: "Enter the room QR text (up to 24 characters).", field: "qrPayload", focus: true });
      return;
    }
    submitting.current = true;
    setPending(true);
    const submittedRevision = revision.current;
    // Keep the submit button focusable while pending. Remember any movement,
    // including leaving and returning to the original element or browser tab.
    let moved = false;
    const originalFocus = document.activeElement;
    const trackFocus = (event: FocusEvent) => { if (event.target !== originalFocus) moved = true; };
    const trackBlur = () => { moved = true; };
    document.addEventListener("focusin", trackFocus);
    document.addEventListener("focusout", trackBlur);
    window.addEventListener("blur", trackBlur);
    const stop = () => {
      document.removeEventListener("focusin", trackFocus);
      document.removeEventListener("focusout", trackBlur);
      window.removeEventListener("blur", trackBlur);
    };
    stopTracking.current = stop;
    try {
      const result = await checkInReservation(request, reservationId, qrPayload);
      if (mounted.current && revision.current === submittedRevision) setFeedback({ result, focus: !moved && document.hasFocus() });
    } catch (failure) {
      if (mounted.current && revision.current === submittedRevision) {
        setFeedback({ error: failure instanceof Error ? failure.message : "Check-in failed. Please try again.", focus: !moved && document.hasFocus() });
      }
    } finally {
      stop();
      submitting.current = false;
      if (mounted.current) setPending(false);
    }
  }

  const result = feedback?.result;
  const fieldError = feedback?.field;
  const readableTime = result ? new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium", timeStyle: "long",
  }).format(new Date(result.checkedInAt)) : "";

  return (
    <section className="page-container max-w-2xl" aria-labelledby="check-in-title">
      <header className="page-heading">
        <h1 id="check-in-title">Check in</h1>
        <p>Check in to your own room reservation using its room QR text.</p>
      </header>
      <form noValidate aria-label="Room check-in" onSubmit={(event) => void submit(event)} className="space-y-4">
        <div>
          <label htmlFor="check-in-reservation">Reservation ID</label>
          <input ref={reservationInput} id="check-in-reservation" type="text" inputMode="numeric" required
            aria-invalid={fieldError === "reservationId" || undefined}
            aria-describedby={fieldError === "reservationId" ? "check-in-field-error" : undefined}
            value={reservationId} onChange={(event) => { clearFeedback(); setReservationId(event.target.value); }} />
          {fieldError === "reservationId" && <p id="check-in-field-error" className="field-error">{feedback?.error}</p>}
        </div>
        <div>
          <label htmlFor="check-in-qr">Simulated room QR</label>
          <input ref={qrInput} id="check-in-qr" type="text" required maxLength={24}
            aria-invalid={fieldError === "qrPayload" || undefined}
            aria-describedby={`check-in-qr-hint${fieldError === "qrPayload" ? " check-in-field-error" : ""}`}
            value={qrPayload} onChange={(event) => { clearFeedback(); setQrPayload(event.target.value); }} />
          <p id="check-in-qr-hint">Enter the scanned text, for example room:123.</p>
          {fieldError === "qrPayload" && <p id="check-in-field-error" className="field-error">{feedback?.error}</p>}
        </div>
        <button type="submit" className="button primary-button aria-disabled:cursor-not-allowed aria-disabled:opacity-60" aria-disabled={pending}>
          {pending ? "Checking in…" : "Check in"}
        </button>
      </form>
      {/* Focus announces the summary; only use a live announcement when focus stays elsewhere. */}
      <div role="status" aria-live="polite" aria-atomic="true" className="mt-4">
        {pending && <p>Submitting check-in. Please wait.</p>}
        {feedback && !feedback.focus && <p className="sr-only">{feedback.error ?? `Check-in recorded for reservation ${result?.id}. Recorded check-in time: ${readableTime}. Reservation status: ${result?.status}.`}</p>}
      </div>
      {feedback && !fieldError && <div ref={summary} tabIndex={-1} role="region" aria-describedby="check-in-summary-content" aria-label={result ? "Check-in result" : "Check-in error"}
        className={feedback.error ? "mt-4 rounded-md border border-error p-4" : "mt-4"}>
        <div id="check-in-summary-content">{result ? <>
          <p>Check-in recorded for reservation {result.id}.</p>
          <p>Recorded check-in time: <time dateTime={result.checkedInAt}>{readableTime}</time> (local time)</p>
          <p>Reservation status: {result.status}</p>
        </> : <p>{feedback.error}</p>}</div>
      </div>}
    </section>
  );
}
