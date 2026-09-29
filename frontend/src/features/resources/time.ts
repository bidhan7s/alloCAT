import type { ResourceSearchFilters } from "./types";

const MIN_DURATION_MINUTES = 15;
const MAX_DURATION_MINUTES = 120;
const ADVANCE_DAYS = 7;

export function validateTimeWindow(
  filters: Pick<ResourceSearchFilters, "startTime" | "endTime">,
  now = new Date(),
): string {
  const { startTime, endTime } = filters;
  if (!startTime && !endTime) return "";
  if (!startTime || !endTime) return "Choose both a start and end time.";

  const start = new Date(startTime);
  const end = new Date(endTime);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return "Enter a valid start and end time.";
  }
  if (start >= end) return "End time must be after start time.";
  if (start < now) return "Start time cannot be in the past.";

  const durationMinutes = (end.getTime() - start.getTime()) / 60_000;
  if (durationMinutes < MIN_DURATION_MINUTES) {
    return "Reservations must be at least 15 minutes.";
  }
  if (durationMinutes > MAX_DURATION_MINUTES) {
    return "Reservations cannot be longer than 2 hours.";
  }
  if (start.getTime() > now.getTime() + ADVANCE_DAYS * 24 * 60 * 60 * 1000) {
    return "Start time must be within the next 7 days.";
  }
  if (start.getMinutes() % 15 !== 0 || end.getMinutes() % 15 !== 0) {
    return "Times must use 15-minute increments.";
  }

  return "";
}

export function earliestStartValue(now = new Date()): string {
  const value = new Date(now);
  value.setSeconds(0, 0);
  const remainder = value.getMinutes() % 15;
  value.setMinutes(value.getMinutes() + (remainder === 0 ? 15 : 15 - remainder));
  return toLocalInputValue(value);
}

export function latestStartValue(now = new Date()): string {
  const value = new Date(now.getTime() + ADVANCE_DAYS * 24 * 60 * 60 * 1000);
  value.setSeconds(0, 0);
  value.setMinutes(value.getMinutes() - (value.getMinutes() % 15));
  return toLocalInputValue(value);
}

function toLocalInputValue(value: Date): string {
  const offset = value.getTimezoneOffset() * 60_000;
  return new Date(value.getTime() - offset).toISOString().slice(0, 16);
}
