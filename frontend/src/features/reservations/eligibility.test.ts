import { describe, expect, it } from "vitest";
import type { PersonalReservation } from "./api";
import { canCancelReservation } from "./eligibility";

const now = Date.parse("2026-10-23T12:00:00Z");
const reservation: PersonalReservation = {
  checkinDeadline: null,
  id: "1", resourceId: "2", resource: null,
  startTime: "2026-10-23T13:00:00Z", endTime: "2026-10-23T14:00:00Z", status: "CONFIRMED",
};

describe("cancellation eligibility", () => {
  it("allows a future confirmed reservation even with missing resource details", () => {
    expect(canCancelReservation(reservation, now)).toBe(true);
  });
  it.each(["ACTIVE", "CANCELLED", "NO_SHOW", "EXPIRED", "COMPLETED", "AWAITING_CHECKIN"])("rejects %s", (status) => {
    expect(canCancelReservation({ ...reservation, status }, now)).toBe(false);
  });
  it.each(["2026-10-23T12:00:00Z", "2026-10-23T11:00:00Z", "invalid"])("rejects a started or invalid start: %s", (startTime) => {
    expect(canCancelReservation({ ...reservation, startTime }, now)).toBe(false);
  });
});
