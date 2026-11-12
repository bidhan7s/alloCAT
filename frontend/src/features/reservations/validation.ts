// Client-side mirror of specs/reservation-rules.md; the backend stays
// authoritative and its errors override these.
import type { BookingRules } from "./api";

export interface TimeSelection {
  date: string;
  startTime: string;
  endTime: string;
  endNextDay?: boolean;
}

export type TimeFieldErrors = Partial<Record<"date" | "startTime" | "endTime", string>>;

export const MIN_DURATION_MINUTES = 15;
// Keep current callers working until the form supplies fetched booking rules.
export const MAX_DURATION_MINUTES = 120;
export const MAX_ADVANCE_DAYS = 7;

export interface LocalTimeRange {
  start: Date;
  end: Date;
}

export function toLocalRange(selection: TimeSelection): LocalTimeRange | null {
  if (!selection.date || !selection.startTime || !selection.endTime) return null;
  const start = new Date(`${selection.date}T${selection.startTime}`);
  const end = new Date(`${selection.date}T12:00`);
  if (selection.endNextDay) end.setDate(end.getDate() + 1);
  const [hours, minutes] = selection.endTime.split(":").map(Number);
  end.setHours(hours, minutes, 0, 0);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return null;
  // Reject wall times skipped by daylight saving instead of silently moving them.
  if (localTime(start) !== selection.startTime || localTime(end) !== selection.endTime) {
    return null;
  }
  return { start, end };
}

function localTime(value: Date): string {
  return `${String(value.getHours()).padStart(2, "0")}:${String(value.getMinutes()).padStart(2, "0")}`;
}

export function withDuration(selection: TimeSelection, minutes: number): TimeSelection {
  const start = new Date(`${selection.date}T${selection.startTime}`);
  if (Number.isNaN(start.getTime())) return selection;
  const end = new Date(start.getTime() + minutes * 60000);
  return {
    ...selection,
    endTime: localTime(end),
    endNextDay: end.toDateString() !== start.toDateString(),
  };
}

export function validateTimeSelection(
  selection: TimeSelection,
  now: Date = new Date(),
  rules: BookingRules = {
    minimumDurationMinutes: MIN_DURATION_MINUTES,
    maximumDurationMinutes: MAX_DURATION_MINUTES,
    advanceDays: MAX_ADVANCE_DAYS,
  },
): TimeFieldErrors {
  const errors: TimeFieldErrors = {};
  if (!selection.date) errors.date = "Choose a date.";
  if (!selection.startTime) errors.startTime = "Choose a start time.";
  if (!selection.endTime) errors.endTime = "Choose an end time.";
  if (Object.keys(errors).length > 0) return errors;

  const range = toLocalRange(selection);
  if (!range) {
    errors.date = "Enter a valid local date and time. Some times are skipped when clocks change.";
    return errors;
  }
  const { start, end } = range;

  if (start < now) {
    errors.startTime = "Pick a time in the future.";
  } else if (end <= start) {
    errors.endTime = "End time must be after the start time.";
  } else {
    const minutes = (end.getTime() - start.getTime()) / 60000;
    if (minutes < rules.minimumDurationMinutes) {
      errors.endTime = `Reservations are at least ${rules.minimumDurationMinutes} minutes.`;
    } else if (minutes > rules.maximumDurationMinutes) {
      errors.endTime = `Reservations are at most ${rules.maximumDurationMinutes} minutes.`;
    }
  }
  if (start.getTime() - now.getTime() > rules.advanceDays * 24 * 60 * 60 * 1000) {
    errors.date = `You can reserve up to ${rules.advanceDays} ${rules.advanceDays === 1 ? "day" : "days"} ahead.`;
  }
  return errors;
}
