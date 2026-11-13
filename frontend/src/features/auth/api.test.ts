import { afterEach, expect, it, vi } from "vitest";

import { request } from "./api";

afterEach(() => vi.unstubAllGlobals());

it("returns an SVG blob through the authenticated request path", async () => {
  const svg = '<svg xmlns="http://www.w3.org/2000/svg"/>';
  const fetchMock = vi.fn().mockResolvedValue(new Response(svg, {
    headers: { "Content-Type": "image/svg+xml" },
  }));
  vi.stubGlobal("fetch", fetchMock);

  const blob = await request<Blob>("/v1/reservations/rooms/9007199254740993/qr", {
    headers: { Authorization: "Bearer existing-token" },
  });

  expect(blob).toBeInstanceOf(Blob);
  expect(blob.type).toBe("image/svg+xml");
  const contents = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob);
  });
  expect(contents).toBe(svg);
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/reservations/rooms/9007199254740993/qr", expect.objectContaining({
    headers: { Authorization: "Bearer existing-token" }, cache: "no-store", redirect: "error",
  }));
});

it("preserves successful JSON responses", async () => {
  const body = { id: "9007199254740993", role: "administrator" };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
  })));

  await expect(request("/v1/users/me")).resolves.toEqual(body);
});

it("preserves empty successful responses", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));

  await expect(request("/v1/auth/logout", { method: "POST" })).resolves.toBeUndefined();
});

it("rejects failed SVG responses through the existing error handling", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<svg/>", {
    status: 403, headers: { "Content-Type": "image/svg+xml" },
  })));

  await expect(request("/v1/reservations/rooms/12/qr")).rejects.toMatchObject({
    status: 403, code: "REQUEST_FAILED", message: "You do not have permission to perform this action.",
  });
});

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

it.each([
  null,
  [{ msg: "Unexpected validation format" }],
  { code: 422, message: { reason: "Invalid interval" } },
  { code: false, message: ["Invalid interval"] },
  { code: "", message: "" },
  { code: " ", message: " " },
])("uses readable fallbacks for unexpected error data: %j", async (detail) => {
  respond(detail, 422);
  await expect(request("/v1/waitlists")).rejects.toMatchObject({
    status: 422, code: "REQUEST_FAILED", message: "Something went wrong. Please try again.",
  });
});

it.each([
  [401, "Please sign in again."],
  [403, "You do not have permission to perform this action."],
])("keeps the %i fallback when the server message is malformed", async (status, message) => {
  respond({ code: "ACCOUNT_REJECTED", message: {} }, status);
  await expect(request("/v1/reservations/booking-rules")).rejects.toMatchObject({
    status, code: "ACCOUNT_REJECTED", message,
  });
});

it("keeps plain-text server errors", async () => {
  respond("That interval is already available to book.", 409);
  await expect(request("/v1/waitlists")).rejects.toMatchObject({
    code: "REQUEST_FAILED", message: "That interval is already available to book.",
  });
});

it("uses a readable fallback for non-JSON service responses", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>Bad gateway</html>", { status: 502 })));
  await expect(request("/v1/reservations/booking-rules")).rejects.toMatchObject({
    status: 502, code: "REQUEST_FAILED", message: "Something went wrong. Please try again.",
  });
});
