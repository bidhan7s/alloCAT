import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, request } from "./api";

afterEach(() => vi.unstubAllGlobals());

function respond(body: unknown, status = 422) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("shared request errors", () => {
  it("preserves feature validation fields and server details", async () => {
    const fieldErrors = [{ field: "desiredEnd", code: "TOO_LONG", message: "Choose a shorter interval." }];
    const details = { maximumDurationMinutes: "90" };
    respond({ detail: { code: "DURATION_OUT_OF_RANGE", message: "Bookings run 15 to 90 minutes.", fieldErrors, details } });

    await expect(request("/v1/waitlists")).rejects.toMatchObject({
      status: 422, code: "DURATION_OUT_OF_RANGE", message: "Bookings run 15 to 90 minutes.", fieldErrors, details,
    });
  });

  it("preserves conflict information without replaying the request", async () => {
    const details = { conflictingStart: "2026-11-12T16:00:00Z", conflictingEnd: "2026-11-12T17:00:00Z" };
    const fetchMock = respond({ detail: { code: "RESERVATION_CONFLICT", message: "That time is taken.", details } }, 409);

    await expect(request("/v1/reservations", { method: "POST" })).rejects.toMatchObject({
      code: "RESERVATION_CONFLICT", message: "That time is taken.", details,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    [401, "You've been signed out. Please sign in again."],
    [403, "You don't have access to this page."],
  ])("keeps the existing %i message and preserves the feature code", async (status, message) => {
    respond({ detail: { code: "ACCOUNT_REJECTED", message: "Server message." } }, status);
    await expect(request("/v1/resources")).rejects.toMatchObject({ status, code: "ACCOUNT_REJECTED", message });
  });

  it("preserves service failure codes and messages", async () => {
    respond({ detail: { code: "BOOKING_RULES_UNAVAILABLE", message: "Booking rules are unavailable. Retry." } }, 503);
    await expect(request("/v1/reservations/booking-rules")).rejects.toMatchObject({
      status: 503, code: "BOOKING_RULES_UNAVAILABLE", message: "Booking rules are unavailable. Retry.",
    });
  });

  it.each([
    [{ detail: "Invalid interval." }, "Invalid interval."],
    [{ detail: [{ msg: "Start is required." }, { msg: "End is required." }] }, "Start is required. End is required."],
    [null, "Something went wrong. Please try again."],
  ])("keeps fallback messages for unstructured errors: %j", async (body, message) => {
    respond(body);
    await expect(request("/v1/resources")).rejects.toMatchObject({ code: "HTTP_422", message, fieldErrors: [], details: {} });
  });

  it("discards malformed error metadata while retaining valid entries", async () => {
    const valid = { field: "endTime", code: "INVALID", message: "Choose an end time." };
    respond({ detail: { code: 123, fieldErrors: [null, [], {}, { ...valid, message: 123 }, valid], details: { valid: "value", invalid: null } } });
    await expect(request("/v1/reservations")).rejects.toMatchObject({
      code: "HTTP_422", fieldErrors: [valid], details: { valid: "value" },
    });
  });

  it("uses a fallback for a non-JSON response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Unavailable", { status: 502 })));
    await expect(request("/v1/resources")).rejects.toMatchObject({ status: 502, code: "HTTP_502", fieldErrors: [], details: {} });
  });

  it("preserves cancellation and forwards the caller's signal", async () => {
    const controller = new AbortController();
    const aborted = new DOMException("Cancelled", "AbortError");
    const fetchMock = vi.fn().mockRejectedValue(aborted);
    vi.stubGlobal("fetch", fetchMock);
    await expect(request("/v1/resources", { signal: controller.signal })).rejects.toBe(aborted);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/resources", expect.objectContaining({ signal: controller.signal, cache: "no-store" }));
  });

  it("reports network failures as ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const failure = request("/v1/resources");
    await expect(failure).rejects.toBeInstanceOf(ApiError);
    await expect(failure).rejects.toMatchObject({ status: 0, code: "NETWORK_ERROR" });
  });
});
