import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, Ref } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../../api";
import { useAuth } from "../auth/context";
import { waitlistLink } from "../waitlists/api";
import type { BookingRules, ReservationCreated } from "./api";
import { createReservation } from "./api";
import { formatTimeRange } from "./format";
import { toLocalRange, validateTimeSelection, withDuration } from "./validation";
import type { TimeFieldErrors, TimeSelection } from "./validation";

const inputClass =
  "mt-1 block w-full rounded-md border border-on-surface/60 bg-surface px-3 py-2.5 text-base aria-invalid:border-error focus-visible:outline-primary-hover";

const primaryButtonClass =
  "inline-flex items-center justify-center rounded-md border border-transparent bg-primary px-5 py-2.5 font-semibold text-on-primary transition duration-150 ease-out hover:bg-primary-hover active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60";

const presetButtonClass =
  "inline-flex min-h-11 items-center justify-center rounded-md border border-primary bg-surface px-3 py-2.5 text-base font-semibold text-primary transition duration-150 ease-out hover:bg-background active:scale-[0.97] aria-pressed:bg-primary aria-pressed:text-on-primary";

const quickDurations = [
  { label: "30 min", minutes: 30 },
  { label: "1 hour", minutes: 60 },
  { label: "1.5 hours", minutes: 90 },
  { label: "2 hours", minutes: 120 },
] as const;

interface FieldProps {
  id: string;
  label: string;
  type: "date" | "time";
  value: string;
  hint: string;
  error?: string;
  autoFocus?: boolean;
  ref: Ref<HTMLInputElement>;
  onChange: (value: string) => void;
  onBlur: () => void;
}

function Field({ id, label, type, value, hint, error, autoFocus, ref, onChange, onBlur }: FieldProps) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-semibold">
        {label}
      </label>
      <p id={`${id}-hint`} className="text-sm text-on-surface/70">
        {hint}
      </p>
      <input
        id={id}
        type={type}
        required
        autoFocus={autoFocus}
        value={value}
        ref={ref}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onBlur}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-hint ${id}-error` : `${id}-hint`}
        className={inputClass}
      />
      {error ? (
        <p id={`${id}-error`} className="mt-1 text-sm text-primary">
          {error}
        </p>
      ) : null}
    </div>
  );
}

interface FormFailure {
  message: string;
  retryable?: boolean;
  takenStart?: string;
  takenEnd?: string;
  waitlistUrl?: string;
}

interface ReservationFormProps {
  rules: BookingRules;
  resourceId: number;
  resourceName?: string;
  onReserved: (reservation: ReservationCreated) => void;
  focusOnMount?: boolean;
}

const TIME_FIELDS = ["date", "startTime", "endTime"] as const;

export function ReservationForm({ rules, resourceId, resourceName, onReserved, focusOnMount }: ReservationFormProps) {
  const { user } = useAuth();
  const [selection, setSelection] = useState<TimeSelection>({
    date: "",
    startTime: "",
    endTime: "",
  });
  const [touched, setTouched] = useState<Partial<Record<keyof TimeSelection, boolean>>>({});
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [serverErrors, setServerErrors] = useState<TimeFieldErrors>({});
  const [failure, setFailure] = useState<FormFailure | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const dateRef = useRef<HTMLInputElement | null>(null);
  const startRef = useRef<HTMLInputElement | null>(null);
  const endRef = useRef<HTMLInputElement | null>(null);
  const requestPending = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const errors: TimeFieldErrors = { ...validateTimeSelection(selection, new Date(), rules) };
  for (const field of TIME_FIELDS) {
    if (serverErrors[field]) errors[field] = serverErrors[field];
  }

  function showError(field: keyof TimeFieldErrors): string | undefined {
    return submitAttempted || touched[field] ? errors[field] : undefined;
  }

  function update<K extends keyof TimeSelection>(field: K, value: TimeSelection[K]) {
    setSelection((prev) => ({ ...prev, [field]: value }));
    setServerErrors({});
    setFailure(null);
  }

  function markTouched(field: keyof TimeSelection) {
    setTouched((prev) => (prev[field] ? prev : { ...prev, [field]: true }));
  }

  const durationFeedback = useMemo(() => {
    if (!selection.startTime || !selection.endTime) return null;
    const range = toLocalRange(selection);
    if (range === null || range.end <= range.start) return null;
    const minutes = Math.round((range.end.getTime() - range.start.getTime()) / 60000);
    const hours = Math.floor(minutes / 60);
    const mins = minutes % 60;
    const text =
      hours > 0
        ? mins > 0
          ? `${hours} hr ${mins} min`
          : `${hours} hour${hours > 1 ? "s" : ""}`
        : `${mins} min`;
    const ok = minutes >= rules.minimumDurationMinutes && minutes <= rules.maximumDurationMinutes;
    return { text, ok, minutes };
  }, [selection, rules]);

  const previewRange = Object.keys(errors).length === 0 ? toLocalRange(selection) : null;

  function applyDurationPreset(addMinutes: number) {
    setSelection((prev) => withDuration(prev, addMinutes));
    setServerErrors({});
    setFailure(null);
    markTouched("endTime");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (requestPending.current) return;
    setSubmitAttempted(true);
    setServerErrors({});
    setFailure(null);

    const range = toLocalRange(selection);
    const currentErrors = validateTimeSelection(selection, new Date(), rules);
    if (Object.keys(currentErrors).length > 0 || range === null) {
      const firstInvalid = currentErrors.date ? dateRef : currentErrors.startTime ? startRef : endRef;
      firstInvalid.current?.focus();
      return;
    }

    requestPending.current = true;
    setSubmitting(true);
    let invalidField: HTMLInputElement | null = null;
    try {
      const created = await createReservation({
        resourceId,
        startTime: range.start.toISOString(),
        endTime: range.end.toISOString(),
      });
      if (mounted.current) onReserved(created);
    } catch (error) {
      if (!mounted.current) return;
      if (error instanceof ApiError) {
        const fieldErrors: TimeFieldErrors = {};
        let handled = false;
        for (const fieldError of error.fieldErrors) {
          if (fieldError.field === "startTime" || fieldError.field === "endTime") {
            fieldErrors[fieldError.field] = fieldError.message;
            handled = true;
          }
        }
        if (handled) {
          setServerErrors(fieldErrors);
          invalidField = fieldErrors.startTime ? startRef.current : endRef.current;
        } else {
          const { conflictingStart, conflictingEnd } = error.details;
          setFailure({
            message: error.message,
            retryable: error.status === 0 || error.status >= 500,
            takenStart:
              error.code === "RESERVATION_CONFLICT" ? conflictingStart : undefined,
            takenEnd: error.code === "RESERVATION_CONFLICT" ? conflictingEnd : undefined,
            waitlistUrl: error.code === "RESERVATION_CONFLICT" && user?.role === "student"
              ? waitlistLink(String(resourceId), resourceName, range.start.toISOString(), range.end.toISOString())
              : undefined,
          });
        }
      } else {
        setFailure({ message: "Something went wrong. Please try again.", retryable: true });
      }
    } finally {
      requestPending.current = false;
      if (mounted.current) setSubmitting(false);
      if (invalidField) requestAnimationFrame(() => { if (mounted.current) invalidField?.focus(); });
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      noValidate
      aria-label={resourceName ? `Reserve ${resourceName}` : "Reserve"}
      className="rounded-lg border border-on-surface/20 border-t-4 border-t-accent bg-surface p-6 shadow-sm"
    >
      {failure ? (
        <div
          role="alert"
          className="mb-6 rounded-md border border-error bg-error-container p-4 text-primary"
        >
          <p className="font-semibold">{failure.message}</p>
          {failure.takenStart && failure.takenEnd ? (
            <p className="mt-1 text-sm">
              Taken:{" "}
              <time dateTime={failure.takenStart}>
                {formatTimeRange(failure.takenStart, failure.takenEnd)}
              </time>
            </p>
          ) : null}
          {failure.waitlistUrl && <Link className="mt-3 inline-block font-semibold" to={failure.waitlistUrl}>Join waitlist for this time</Link>}
        </div>
      ) : null}

      <fieldset disabled={submitting} className="space-y-6">
        <Field
          id="reserve-date"
          label="Reservation date"
          type="date"
          value={selection.date}
          hint={`Reservations are available up to ${rules.advanceDays} ${rules.advanceDays === 1 ? "day" : "days"} in advance.`}
          error={showError("date")}
          ref={dateRef}
          autoFocus={focusOnMount}
          onChange={(value) => update("date", value)}
          onBlur={() => markTouched("date")}
        />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            id="reserve-start"
            label="Start time"
            type="time"
            value={selection.startTime}
            hint="Must be in the future (local time)."
            error={showError("startTime")}
            ref={startRef}
            onChange={(value) => update("startTime", value)}
            onBlur={() => markTouched("startTime")}
          />
          <Field
            id="reserve-end"
            label="End time"
            type="time"
            value={selection.endTime}
            hint={`Allowed duration: ${rules.minimumDurationMinutes}–${rules.maximumDurationMinutes} minutes.`}
            error={showError("endTime")}
            ref={endRef}
            onChange={(value) => update("endTime", value)}
            onBlur={() => markTouched("endTime")}
          />
        </div>

        <label className="flex min-h-11 cursor-pointer items-center gap-3 text-base">
          <input
            type="checkbox"
            checked={selection.endNextDay ?? false}
            onChange={(event) => update("endNextDay", event.target.checked)}
            className="h-5 w-5 shrink-0"
          />
          Ends the next day
        </label>

        {selection.date !== "" && selection.startTime !== "" ? (
          <div className="space-y-2">
            <p id="duration-label" className="text-sm font-semibold">Set duration</p>
            <div role="group" aria-labelledby="duration-label" className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
              {quickDurations.filter((preset) => preset.minutes >= rules.minimumDurationMinutes && preset.minutes <= rules.maximumDurationMinutes).map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  className={presetButtonClass}
                  aria-pressed={durationFeedback?.minutes === preset.minutes}
                  onClick={() => applyDurationPreset(preset.minutes)}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        <div aria-live="polite" aria-atomic="true">
          {durationFeedback ? (
            <div className="border-t border-on-surface/20 pt-4">
              <p className="text-sm text-on-surface/70">
                Duration: <strong className="text-primary">{durationFeedback.text}</strong>
                {durationFeedback.ok ? null : (
                  <span className="font-semibold text-primary">
                    {" "}
                    (outside the allowed {rules.minimumDurationMinutes}–{rules.maximumDurationMinutes} minutes)
                  </span>
                )}
              </p>
              {durationFeedback.ok && previewRange ? (
                <p className="mt-1 text-base text-primary">
                  {formatTimeRange(previewRange.start.toISOString(), previewRange.end.toISOString())}
                </p>
              ) : null}
            </div>
          ) : null}
        </div>

        <div className="pt-2">
          <button type="submit" className={`${primaryButtonClass} w-full sm:w-auto`} disabled={submitting}>
            {submitting ? "Reserving…" : failure?.retryable ? "Retry" : "Reserve"}
          </button>
        </div>
      </fieldset>
    </form>
  );
}
