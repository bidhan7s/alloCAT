import { describe, expect, it } from "vitest";
import type { PersonalReservation } from "./api";
import { canCancelReservation, canCheckInReservation } from "./eligibility";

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

describe("check-in eligibility", () => {
  const room: PersonalReservation = {
    ...reservation,
    resource: { id: "2", name: "Study room", kind: "ROOM", location: "Library" },
    checkinDeadline: "2026-10-23T13:23:00Z",
  };

  it.each([
    ["2026-10-23T12:59:59.999Z", false],
    ["2026-10-23T13:00:00Z", true],
    ["2026-10-23T13:22:59.999Z", true],
    ["2026-10-23T13:23:00Z", false],
    ["2026-10-23T13:24:00Z", false],
  ])("uses the stored window at %s", (time, expected) => {
    expect(canCheckInReservation(room, Date.parse(time))).toBe(expected);
  });

  it.each(["ACTIVE", "CANCELLED", "NO_SHOW", "EXPIRED", "COMPLETED", "AWAITING_CHECKIN"])("rejects %s", (status) => {
    expect(canCheckInReservation({ ...room, status }, Date.parse(room.startTime))).toBe(false);
  });

  it("excludes equipment even when a deadline is present", () => {
    const equipment = { ...room, resource: { ...room.resource!, kind: "EQUIPMENT" as const } };
    expect(canCheckInReservation(equipment, Date.parse(room.startTime))).toBe(false);
  });

  it.each([
    { resource: null },
    { checkinDeadline: null },
    { checkinDeadline: "invalid" },
    { startTime: "invalid" },
  ])("excludes missing or invalid check-in data %j", (fields) => {
    expect(canCheckInReservation({ ...room, ...fields }, Date.parse(room.startTime))).toBe(false);
  });
});
