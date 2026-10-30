import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import type { JoinWaitlistInput, WaitlistEntry } from "./api";

function localInput(iso?: string) {
  if (!iso) return "";
  const date = new Date(iso);
  if (!Number.isFinite(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

interface Props {
  resourceId: number;
  resourceName: string;
  initialStart?: string;
  initialEnd?: string;
  entries: WaitlistEntry[];
  busy: boolean;
  onJoin: (input: JoinWaitlistInput) => Promise<void>;
}

export function JoinWaitlistForm({ resourceId, resourceName, initialStart, initialEnd, entries, busy, onJoin }: Props) {
  const [start, setStart] = useState(() => localInput(initialStart));
  const [end, setEnd] = useState(() => localInput(initialEnd));
  const [error, setError] = useState("");
  const [invalidField, setInvalidField] = useState<"start" | "end" | null>(null);
  const startRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLInputElement>(null);
  const startDate = new Date(start);
  const endDate = new Date(end);
  const alreadyJoined = entries.some(entry => entry.resourceId === String(resourceId)
    && new Date(entry.desiredStart).getTime() === startDate.getTime()
    && new Date(entry.desiredEnd).getTime() === endDate.getTime());

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || alreadyJoined) return;
    setError("");
    setInvalidField(null);
    if (!start || !Number.isFinite(startDate.getTime()) || localInput(startDate.toISOString()) !== start) {
      setError("Choose a valid start date and time.");
      setInvalidField("start");
      startRef.current?.focus();
      return;
    }
    if (startDate.getTime() < Date.now()) {
      setError("Choose a start time in the future.");
      setInvalidField("start");
      startRef.current?.focus();
      return;
    }
    if (!end || !Number.isFinite(endDate.getTime()) || localInput(endDate.toISOString()) !== end || endDate <= startDate) {
      setError("Choose a valid end date and time after the start.");
      setInvalidField("end");
      endRef.current?.focus();
      return;
    }
    // The service checks current duration/advance limits; do not freeze its
    // configurable policy to the booking form's frontend defaults.
    await onJoin({ resourceId, desiredStart: startDate.toISOString(), desiredEnd: endDate.toISOString() });
  }

  return <form onSubmit={submit} noValidate aria-label={`Join waitlist for ${resourceName}`} className="welcome-card space-y-4">
    <h2>Join a waitlist for {resourceName}</h2>
    <p>Choose the time you need. Only unavailable times can be waitlisted. Joining does not reserve or hold the resource.</p>
    <p id="waitlist-time-hint" className="muted">Times are in your local timezone. The current booking duration and advance limits apply.</p>
    {error && <p role="alert" id="waitlist-time-error" className="error-alert">{error}</p>}
    <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
      <div>
        <label htmlFor="waitlist-start">Start date and time</label>
        <input ref={startRef} id="waitlist-start" type="datetime-local" required value={start}
          aria-invalid={invalidField === "start" || undefined}
          aria-describedby={error ? "waitlist-time-hint waitlist-time-error" : "waitlist-time-hint"}
          onChange={event => { setStart(event.target.value); setError(""); setInvalidField(null); }} />
      </div>
      <div>
        <label htmlFor="waitlist-end">End date and time</label>
        <input ref={endRef} id="waitlist-end" type="datetime-local" required value={end}
          aria-invalid={invalidField === "end" || undefined}
          aria-describedby={error ? "waitlist-time-hint waitlist-time-error" : "waitlist-time-hint"}
          onChange={event => { setEnd(event.target.value); setError(""); setInvalidField(null); }} />
      </div>
    </fieldset>
    <div className="flex flex-wrap items-center gap-4">
      <button className="button primary-button w-auto! mt-0!" type="submit" disabled={busy || alreadyJoined}>
        {alreadyJoined ? "Already joined" : busy ? "Please wait..." : "Join waitlist"}
      </button>
      <Link to={`/reserve?${new URLSearchParams({ resourceId: String(resourceId), name: resourceName })}`}>Try booking this resource</Link>
    </div>
  </form>;
}
