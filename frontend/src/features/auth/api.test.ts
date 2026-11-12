import { afterEach, expect, it, vi } from "vitest";

import { request } from "./api";

afterEach(() => vi.unstubAllGlobals());

function respond(detail: unknown, status: number) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail }), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

it("preserves waitlist field messages and details without retrying", async () => {
  const details = { maximumDurationMinutes: 90 };
  const fetchMock = respond({
    code: "DURATION_OUT_OF_RANGE", message: "Choose a shorter interval.",
    fieldErrors: [{ field: "desiredEnd", code: "TOO_LONG", message: "Maximum 90 minutes." }], details,
  }, 422);

  await expect(request("/v1/waitlists", { method: "POST" })).rejects.toMatchObject({
    status: 422, code: "DURATION_OUT_OF_RANGE", message: "Choose a shorter interval.",
    fieldErrors: { desiredEnd: "Maximum 90 minutes." }, details,
  });
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it("keeps registration field messages in their existing format", async () => {
  respond({ code: "EMAIL_ALREADY_REGISTERED", message: "Email already registered.",
    fieldErrors: [{ field: "email", message: "Choose another email." }] }, 409);

  await expect(request("/v1/auth/register")).rejects.toMatchObject({
    code: "EMAIL_ALREADY_REGISTERED", fieldErrors: { email: "Choose another email." }, details: {},
  });
});

it("ignores malformed field entries and details", async () => {
  respond({ fieldErrors: [null, {}, { field: "desiredEnd", message: 90 }], details: [] }, 422);
  await expect(request("/v1/waitlists")).rejects.toMatchObject({ fieldErrors: {}, details: {} });
});

it("keeps the safe service failure message and the server code and details", async () => {
  respond({ code: "BOOKING_RULES_UNAVAILABLE", message: "Internal service information.",
    details: { retryAfterSeconds: 5 } }, 503);
  await expect(request("/v1/reservations/booking-rules")).rejects.toMatchObject({
    status: 503, code: "BOOKING_RULES_UNAVAILABLE", message: "Something went wrong. Please try again.",
    details: { retryAfterSeconds: 5 },
  });
});

it("forwards the abort signal and preserves cancellation", async () => {
  const controller = new AbortController();
  const aborted = new DOMException("Session ended", "AbortError");
  const fetchMock = vi.fn().mockRejectedValue(aborted);
  vi.stubGlobal("fetch", fetchMock);

  await expect(request("/v1/waitlists", { signal: controller.signal })).rejects.toBe(aborted);
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/waitlists", expect.objectContaining({
    signal: controller.signal, cache: "no-store", redirect: "error",
  }));
});
