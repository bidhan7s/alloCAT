import { useEffect, useRef, useState, type FormEvent } from "react";

import { useAuth } from "../auth/context";
import { checkInReservation, type ReservationCheckedIn } from "./api";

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
  const [result, setResult] = useState<ReservationCheckedIn | null>(null);
  const [error, setError] = useState("");
  const submitting = useRef(false);
  const revision = useRef(0);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; revision.current += 1; };
  }, []);

  function clearFeedback() {
    revision.current += 1;
    setResult(null);
    setError("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    clearFeedback();
    // Compare decimal strings without converting bigint IDs to JavaScript numbers.
    if (!/^[1-9]\d{0,18}$/.test(reservationId)
      || (reservationId.length === 19 && reservationId > "9223372036854775807")) {
      setError("Enter a reservation ID from 1 to 9223372036854775807.");
      return;
    }
    if (!qrPayload || qrPayload.length > 24) {
      setError("Enter the room QR text (up to 24 characters).");
      return;
    }
    submitting.current = true;
    setPending(true);
    const submittedRevision = revision.current;
    try {
      const response = await checkInReservation(request, reservationId, qrPayload);
      if (mounted.current && revision.current === submittedRevision) setResult(response);
    } catch (failure) {
      if (mounted.current && revision.current === submittedRevision) {
        setError(failure instanceof Error ? failure.message : "Check-in failed. Please try again.");
      }
    } finally {
      submitting.current = false;
      if (mounted.current) setPending(false);
    }
  }

  return (
    <section className="page-container max-w-2xl" aria-labelledby="check-in-title">
      <header className="page-heading">
        <h1 id="check-in-title">Check in</h1>
        <p>Check in to your own room reservation using its room QR text.</p>
      </header>
      <form aria-label="Room check-in" onSubmit={(event) => void submit(event)} className="space-y-4">
        <div>
          <label htmlFor="check-in-reservation">Reservation ID</label>
          <input id="check-in-reservation" type="text" inputMode="numeric" required
            value={reservationId} onChange={(event) => { clearFeedback(); setReservationId(event.target.value); }} />
        </div>
        <div>
          <label htmlFor="check-in-qr">Simulated room QR</label>
          <input id="check-in-qr" type="text" required maxLength={24} aria-describedby="check-in-qr-hint"
            value={qrPayload} onChange={(event) => { clearFeedback(); setQrPayload(event.target.value); }} />
          <p id="check-in-qr-hint">Enter the scanned text, for example room:123.</p>
        </div>
        <button type="submit" className="button primary-button" disabled={pending}>
          {pending ? "Checking in…" : "Check in"}
        </button>
      </form>
      <div role="status" aria-live="polite" aria-atomic="true" className="mt-4">
        {pending && <p>Submitting check-in. Please wait.</p>}
        {result && <>
          <p>Check-in recorded for reservation {result.id}.</p>
          <p>Recorded check-in time: <time dateTime={result.checkedInAt}>{result.checkedInAt}</time> (UTC)</p>
          <p>Reservation status: {result.status}</p>
        </>}
      </div>
      {error && <p role="alert" className="mt-4 rounded-md border border-error p-4">{error}</p>}
    </section>
  );
}
