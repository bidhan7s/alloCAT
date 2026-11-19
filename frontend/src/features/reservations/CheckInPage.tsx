import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth/context";
import { checkInReservation, getPersonalReservations, type PersonalReservation, type ReservationCheckedIn } from "./api";
import { canCheckInReservation } from "./eligibility";
import { formatTimeRange } from "./format";
import { CameraScanner } from "./CameraScanner";

type Field = "reservationId" | "qrPayload";
type Feedback = { result?: ReservationCheckedIn; error?: string; field?: Field; focus: boolean };

export function CheckInPage() {
  const { user, status } = useAuth();
  const [params] = useSearchParams();
  const reservationId = params.get("reservationId");
  if (status !== "authenticated" || !user) return null;
  const sessionKey = JSON.stringify([user.id, user.role, reservationId]);
  return reservationId === null
    ? <CheckInForm key={sessionKey} />
    : <SelectedCheckIn key={sessionKey} reservationId={reservationId} />;
}

function SelectionMessage({ children }: { children: string }) {
  return <section className="page-container max-w-2xl">
    <h1>Check in</h1>
    <p role="status">{children}</p>
    <Link to="/my-reservations">Back to My Reservations</Link>
  </section>;
}

function SelectedCheckIn({ reservationId }: { reservationId: string }) {
  const { request } = useAuth();
  const [selected, setSelected] = useState<PersonalReservation | null>();
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    void getPersonalReservations(request, controller.signal).then((response) => {
      if (active) setSelected(response.items.find((item) => item.id === reservationId) ?? null);
    }).catch(() => {
      if (active) setError("We couldn't load your reservations. Please try again from My Reservations.");
    });
    return () => { active = false; controller.abort(); };
  }, [request, reservationId]);

  if (error) return <SelectionMessage>{error}</SelectionMessage>;
  if (selected === undefined) return <p role="status">Loading your reservation…</p>;
  if (!selected || !canCheckInReservation(selected, Date.now())) {
    return <SelectionMessage>This reservation is unavailable for check-in. Choose an eligible room booking from My Reservations.</SelectionMessage>;
  }
  return <CheckInForm selected={selected} />;
}

function CheckInForm({ selected }: { selected?: PersonalReservation }) {
  const { request } = useAuth();
  const [reservationId, setReservationId] = useState(selected?.id ?? "");
  const [qrPayload, setQrPayload] = useState("");
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [selectionUnavailable, setSelectionUnavailable] = useState(false);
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

  function qrError(value: string) {
    if (!selected) return undefined;
    if (/[\r\n]/.test(value)) {
      return "This QR code contains a line break. Rescan it or enter the room code manually.";
    }
    const match = /^room:([1-9][0-9]{0,18})$/.exec(value);
    const id = match?.[1];
    if (!id || match[0] !== value || (id.length === 19 && id > "9223372036854775807")) {
      return "This is not a valid room QR code. Scan a room QR code or enter its text, for example room:123.";
    }
    if (id !== selected.resourceId) return "This QR code identifies a different room. Scan or enter the QR text for your reserved room.";
  }

  function updateQrPayload(value: string) {
    clearFeedback();
    setQrPayload(value);
    const error = qrError(value);
    if (error) setFeedback({ error, field: "qrPayload", focus: false });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    clearFeedback();
    if (selected && !canCheckInReservation(selected, Date.now())) {
      setSelectionUnavailable(true);
      return;
    }
    // Compare decimal strings without converting bigint IDs to JavaScript numbers.
    if (!/^[1-9]\d{0,18}$/.test(reservationId)
      || (reservationId.length === 19 && reservationId > "9223372036854775807")) {
      setFeedback({ error: "Enter a reservation ID from 1 to 9223372036854775807.", field: "reservationId", focus: true });
      return;
    }
    const error = (qrPayload ? qrError(qrPayload) : undefined)
      ?? (!qrPayload || qrPayload.length > 24 ? "Enter the room QR text (up to 24 characters)." : undefined);
    if (error) {
      setFeedback({ error, field: "qrPayload", focus: true });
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
      const result = await checkInReservation(request, selected?.id ?? reservationId, qrPayload);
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

  if (selectionUnavailable) {
    return <SelectionMessage>This reservation is unavailable for check-in. Choose an eligible room booking from My Reservations.</SelectionMessage>;
  }

  return (
    <section className="page-container max-w-2xl" aria-labelledby="check-in-title">
      <header className="page-heading">
        <h1 id="check-in-title">Check in</h1>
        <p>Check in to your own room reservation using its room QR text.</p>
      </header>
      {selected && <div className="mb-4">
        <h2>{selected.resource?.name}</h2>
        <p>{selected.resource?.location}</p>
        <dl>
          <dt>Reserved time (local time)</dt>
          <dd>{formatTimeRange(selected.startTime, selected.endTime)}</dd>
          <dt>Check-in deadline (local time)</dt>
          <dd><time dateTime={selected.checkinDeadline!}>{new Intl.DateTimeFormat(undefined, {
            dateStyle: "medium", timeStyle: "long",
          }).format(new Date(selected.checkinDeadline!))}</time></dd>
        </dl>
      </div>}
      <form noValidate aria-label="Room check-in" onSubmit={(event) => void submit(event)} className="space-y-4">
        {!selected && <div>
          <label htmlFor="check-in-reservation">Reservation ID</label>
          <input ref={reservationInput} id="check-in-reservation" type="text" inputMode="numeric" required
            aria-invalid={fieldError === "reservationId" || undefined}
            aria-describedby={fieldError === "reservationId" ? "check-in-field-error" : undefined}
            value={reservationId} onChange={(event) => { clearFeedback(); setReservationId(event.target.value); }} />
          {fieldError === "reservationId" && <p id="check-in-field-error" className="field-error">{feedback?.error}</p>}
        </div>}
        {selected && !pending && <CameraScanner onScan={(value) => {
          if (!submitting.current) updateQrPayload(value);
        }} />}
        <div>
          <label htmlFor="check-in-qr">Room QR code</label>
          <input ref={qrInput} id="check-in-qr" type="text" required maxLength={24}
            aria-invalid={fieldError === "qrPayload" || undefined}
            aria-describedby={`check-in-qr-hint${fieldError === "qrPayload" ? " check-in-field-error" : ""}`}
            value={qrPayload} onChange={(event) => updateQrPayload(event.target.value)} />
          <p id="check-in-qr-hint">
            {selected ? "Scanning fills this field. You can also enter the code manually" : "Enter the room code manually"}, for example room:123. Press Check in to confirm.
          </p>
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
