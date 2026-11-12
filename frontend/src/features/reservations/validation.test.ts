import { expect, it } from "vitest";
import { toLocalRange, validateTimeSelection, withDuration } from "./validation";
import type { LocalTimeRange, TimeSelection } from "./validation";

// Fixed reference point: 2026-06-01 09:00 local time, far from any clock change.
const NOW = new Date(2026, 5, 1, 9, 0);
const selection = (overrides: Partial<TimeSelection> = {}): TimeSelection => ({
  date: "2026-06-01",
  startTime: "10:00",
  endTime: "11:00",
  ...overrides,
});

function rangeOf(sel: TimeSelection): LocalTimeRange {
  const range = toLocalRange(sel);
  if (!range) throw new Error("expected a local time range");
  return range;
}

it("parses a same-day selection into local start and end", () => {
  const range = rangeOf(selection());
  expect(range.start.getHours()).toBe(10);
  expect(range.end.getHours()).toBe(11);
  expect(range.end.getTime() - range.start.getTime()).toBe(60 * 60000);
});

it("rolls the end into the next day when endNextDay is set", () => {
  const range = rangeOf(selection({ startTime: "23:00", endTime: "01:00", endNextDay: true }));
  expect(range.end.getHours()).toBe(1);
  expect(range.end.getTime() - range.start.getTime()).toBe(2 * 60 * 60000);
});

it("returns null for missing fields or an unparseable date", () => {
  expect(toLocalRange(selection({ endTime: "" }))).toBeNull();
  // Note: out-of-range days roll over (new Date("2026-02-31") is Mar 3), so the
  // null guard only covers strings Date rejects outright. The date input itself
  // clamps to real days, so rollover strings never reach this from the form.
  expect(toLocalRange(selection({ date: "not-a-date" }))).toBeNull();
});

it("withDuration sets the end from the start plus the given minutes", () => {
  const next = withDuration(selection(), 45);
  expect(next.endTime).toBe("10:45");
  expect(next.endNextDay).toBe(false);
});

it("withDuration marks endNextDay when the duration crosses midnight", () => {
  const next = withDuration(selection({ startTime: "23:30" }), 45);
  expect(next.endTime).toBe("00:15");
  expect(next.endNextDay).toBe(true);
});

it("withDuration returns the selection unchanged when the start is invalid", () => {
  const bad = selection({ date: "2026-13-01" });
  expect(withDuration(bad, 30)).toBe(bad);
});

it("requires all three fields", () => {
  expect(validateTimeSelection({ date: "", startTime: "", endTime: "" }, NOW)).toEqual({
    date: "Choose a date.",
    startTime: "Choose a start time.",
    endTime: "Choose an end time.",
  });
});

it("rejects an unparseable date and time combination", () => {
  expect(validateTimeSelection(selection({ date: "not-a-date" }), NOW)).toEqual({
    date: "Enter a valid local date and time. Some times are skipped when clocks change.",
  });
});

it("rejects a start in the past", () => {
  expect(validateTimeSelection(selection({ startTime: "08:00", endTime: "09:30" }), NOW))
    .toEqual({ startTime: "Pick a time in the future." });
});

it("rejects an end at or before the start", () => {
  for (const endTime of ["09:30", "10:00"]) {
    expect(validateTimeSelection(selection({ endTime }), NOW))
      .toEqual({ endTime: "End time must be after the start time." });
  }
});

it("rejects durations under 15 minutes and over 120 minutes", () => {
  expect(validateTimeSelection(selection({ endTime: "10:14" }), NOW))
    .toEqual({ endTime: "Reservations are at least 15 minutes." });
  expect(validateTimeSelection(selection({ endTime: "12:01" }), NOW))
    .toEqual({ endTime: "Reservations are at most 120 minutes." });
});

it("allows exactly 15 minutes and exactly 120 minutes", () => {
  expect(validateTimeSelection(selection({ endTime: "10:15" }), NOW)).toEqual({});
  expect(validateTimeSelection(selection({ endTime: "12:00" }), NOW)).toEqual({});
});

it("rejects starts more than 7 days ahead", () => {
  expect(validateTimeSelection(selection({ date: "2026-06-09" }), NOW))
    .toEqual({ date: "You can reserve up to 7 days ahead." });
});

it("allows a start exactly 7 days ahead and accepts a valid selection", () => {
  expect(validateTimeSelection(selection({ date: "2026-06-08", startTime: "09:00" }), NOW))
    .toEqual({});
  expect(validateTimeSelection(selection(), NOW)).toEqual({});
});

it("uses supplied duration limits and accepts their exact boundaries", () => {
  const rules = { minimumDurationMinutes: 30, maximumDurationMinutes: 90, advanceDays: 3 };
  expect(validateTimeSelection(selection({ endTime: "10:29" }), NOW, rules))
    .toEqual({ endTime: "Reservations are at least 30 minutes." });
  expect(validateTimeSelection(selection({ endTime: "11:31" }), NOW, rules))
    .toEqual({ endTime: "Reservations are at most 90 minutes." });
  expect(validateTimeSelection(selection({ endTime: "10:30" }), NOW, rules)).toEqual({});
  expect(validateTimeSelection(selection({ endTime: "11:30" }), NOW, rules)).toEqual({});
});

it("accepts a longer duration and later date when supplied rules permit them", () => {
  const rules = { minimumDurationMinutes: 15, maximumDurationMinutes: 180, advanceDays: 14 };
  expect(validateTimeSelection(selection({ date: "2026-06-12", endTime: "13:00" }), NOW, rules)).toEqual({});
});

it.each([1, 3, 14])("enforces a supplied %i-day window at the exact boundary", (advanceDays) => {
  const rules = { minimumDurationMinutes: 15, maximumDurationMinutes: 120, advanceDays };
  const date = `2026-06-${String(1 + advanceDays).padStart(2, "0")}`;
  expect(validateTimeSelection(selection({ date, startTime: "09:00" }), NOW, rules)).toEqual({});
  expect(validateTimeSelection(selection({ date, startTime: "09:01" }), NOW, rules))
    .toEqual({ date: `You can reserve up to ${advanceDays} ${advanceDays === 1 ? "day" : "days"} ahead.` });
});

it("keeps next-day handling and rejects past starts with supplied rules", () => {
  const rules = { minimumDurationMinutes: 15, maximumDurationMinutes: 90, advanceDays: 3 };
  expect(validateTimeSelection(selection({ startTime: "23:30", endTime: "01:00", endNextDay: true }), NOW, rules))
    .toEqual({});
  expect(validateTimeSelection(selection({ startTime: "08:00" }), NOW, rules))
    .toEqual({ startTime: "Pick a time in the future." });
});
