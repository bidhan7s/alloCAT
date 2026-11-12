import { describe, expect, it, vi } from "vitest";

import type { ApiRequest } from "../../api";
import { ApiError } from "../auth/api";
import { checkInReservation, getBookingRules, type ReservationCheckedIn } from "./api";

describe("getBookingRules", () => {
  const defaults = { minimumDurationMinutes: 15, maximumDurationMinutes: 120, advanceDays: 7 };

  it.each([
    defaults,
    { minimumDurationMinutes: 15, maximumDurationMinutes: 90, advanceDays: 3 },
    { minimumDurationMinutes: 30, maximumDurationMinutes: 180, advanceDays: 14 },
  ])("reads live limits through the supplied authenticated request: %j", async (rules) => {
    const request = vi.fn<ApiRequest>().mockResolvedValue(rules);
    const signal = new AbortController().signal;

    await expect(getBookingRules(request as ApiRequest, signal)).resolves.toEqual(rules);
    expect(request).toHaveBeenCalledExactlyOnceWith("/v1/reservations/booking-rules", { signal });
  });

  it.each([
    null,
    {},
    { ...defaults, minimumDurationMinutes: 0 },
    { ...defaults, minimumDurationMinutes: 150 },
    { ...defaults, maximumDurationMinutes: "120" },
    { ...defaults, maximumDurationMinutes: 90.5 },
    { ...defaults, advanceDays: -1 },
    { ...defaults, advanceDays: null },
  ])("rejects unusable rules rather than replacing them with defaults: %j", async (rules) => {
    const request = vi.fn<ApiRequest>().mockResolvedValue(rules);

    await expect(getBookingRules(request as ApiRequest, new AbortController().signal)).rejects.toMatchObject({
      code: "INVALID_RESPONSE", message: "Booking rules are unavailable. Please try again.",
    });
  });

  it.each([
    new ApiError(401, "INVALID_OR_INACTIVE_ACCOUNT", "Please sign in again."),
    new ApiError(503, "ACCOUNT_CHECK_UNAVAILABLE", "Please try again."),
    new DOMException("Session ended", "AbortError"),
  ])("preserves failures and cancellation without retrying: $message", async (error) => {
    const request = vi.fn<ApiRequest>().mockRejectedValue(error);

    await expect(getBookingRules(request as ApiRequest, new AbortController().signal)).rejects.toBe(error);
    expect(request).toHaveBeenCalledTimes(1);
  });
});

describe("checkInReservation", () => {
  it("uses the authenticated request with the exact string ID and only the scanned payload", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValue({});

    await checkInReservation(request as ApiRequest, "9223372036854775807", "room:123");

    expect(request).toHaveBeenCalledExactlyOnceWith(
      "/v1/reservations/9223372036854775807/check-in",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ qrPayload: "room:123" }),
      },
    );
  });

  it("encodes the reservation ID as a single path segment", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValue({});

    await checkInReservation(request as ApiRequest, "42/other?x=1", "room:123");

    expect(request.mock.calls[0][0]).toBe("/v1/reservations/42%2Fother%3Fx%3D1/check-in");
  });

  it.each(["ACTIVE", "COMPLETED", "EXPIRED"] as const)(
    "preserves the server timestamp and %s status, including historical repeats",
    async (status) => {
      const result: ReservationCheckedIn = {
        id: "9223372036854775807",
        status,
        checkedInAt: "2026-10-26T15:04:00.123456Z",
      };
      const request = vi.fn<ApiRequest>().mockResolvedValue(result);

      await expect(checkInReservation(request as ApiRequest, result.id, "room:123")).resolves.toBe(result);
    },
  );

  it.each([
    new ApiError(401, "INVALID_OR_INACTIVE_ACCOUNT", "Please sign in again."),
    new ApiError(409, "CHECKIN_WINDOW_CLOSED", "The check-in window has closed."),
    new ApiError(422, "INVALID_ROOM_QR", "Scan a valid room QR code."),
    new ApiError(503, "RESOURCE_SERVICE_UNAVAILABLE", "Please try again."),
    new Error("Network failure"),
    new DOMException("Session ended", "AbortError"),
  ])("propagates $name: $message unchanged without retrying", async (error) => {
    const request = vi.fn<ApiRequest>().mockRejectedValue(error);

    await expect(checkInReservation(request as ApiRequest, "42", "room:123")).rejects.toBe(error);
    expect(request).toHaveBeenCalledTimes(1);
  });
});
