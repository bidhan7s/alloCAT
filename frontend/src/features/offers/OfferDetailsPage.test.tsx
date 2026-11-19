import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import App from "../../App";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { ApiError } from "../auth/api";
import type { OfferDetails } from "./api";

const offer: OfferDetails = {
  id: "17", resourceId: "12", status: "PENDING",
  startTime: "2030-01-06T15:00:00Z", endTime: "2030-01-06T16:00:00Z",
  readyAt: "2030-01-05T14:00:00Z", expiresAt: "2030-01-05T14:05:00Z",
  serverTime: "2030-01-05T14:01:00Z", leaveRequestedAt: null,
};
function auth(request: ApiRequest, role: "student" | "administrator" | "anonymous" = "student", id = "1"): AuthState {
  return {
    user: role === "anonymous" ? null : { id, name: "User", email: "user@example.com", role },
    status: role === "anonymous" ? "anonymous" : "authenticated", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
}
function view(value: AuthState, path = "/offers/17") {
  return <MemoryRouter initialEntries={[path]}><AuthContext.Provider value={value}><App /></AuthContext.Provider></MemoryRouter>;
}
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

it.each(["student", "administrator"] as const)("opens fresh owned offer details for %s and focuses the heading", async role => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(offer);
  render(view(auth(request as ApiRequest, role)));
  await screen.findByText("Offer pending.");
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Offer details" }));
  expect(request).toHaveBeenCalledExactlyOnceWith("/v1/reservations/offers/17", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(screen.getByRole("link", { name: "View resource" }).getAttribute("href")).toBe("/resources/12");
  expect(screen.getByRole("link", { name: "Back to notifications" }).getAttribute("href")).toBe("/notifications");
});

it("requires sign-in before requesting private offer details", () => {
  const request = vi.fn<ApiRequest>();
  render(view(auth(request as ApiRequest, "anonymous")));
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
});

it("rejects an invalid offer URL without requesting it", () => {
  const request = vi.fn<ApiRequest>();
  render(view(auth(request as ApiRequest), "/offers/not-an-id"));
  expect(screen.getByText("This offer is no longer available.")).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
});

it("shows loading without guessing an offer's status", async () => {
  let resolve!: (value: unknown) => void;
  const request = vi.fn<ApiRequest>().mockImplementation(() => new Promise(done => { resolve = done; }));
  render(view(auth(request as ApiRequest)));
  expect(screen.getByRole("status").textContent).toBe("Loading offer...");
  expect(screen.queryByText("Offer pending.")).toBeNull();
  await act(async () => resolve(offer));
  await screen.findByText("Offer pending.");
});

it.each([
  ["CLAIMED", "Offer already accepted."],
  ["DECLINED", "Offer declined."],
  ["EXPIRED", "This offer has expired."],
  ["INVALIDATED", "This offer is no longer available."],
] as const)("displays the current %s state instead of inferring availability from notification data", async (status, message) => {
  const request = vi.fn<ApiRequest>().mockResolvedValue({ ...offer, status, serverTime: "2030-01-05T14:06:00Z" });
  render(view(auth(request as ApiRequest)));
  await screen.findByText(message);
  expect(screen.queryByText("Offer pending.")).toBeNull();
});

it("recognises expiry while the stored status is still pending", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue({ ...offer, serverTime: offer.expiresAt });
  render(view(auth(request as ApiRequest)));
  await screen.findByText("This offer has expired.");
});

it("shows that an offer is unavailable after the user has left its waitlist", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue({ ...offer, leaveRequestedAt: offer.serverTime });
  render(view(auth(request as ApiRequest)));
  await screen.findByText("You have left this waitlist. This offer is no longer available.");
});

it.each([403, 404])("handles a %s lookup as unavailable without exposing ownership", async status => {
  const request = vi.fn<ApiRequest>().mockRejectedValue(new ApiError(status, "OFFER_NOT_FOUND", "Missing"));
  render(view(auth(request as ApiRequest)));
  await screen.findByText("This offer is no longer available.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("offers keyboard Retry on a failed check instead of claiming expiry", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockRejectedValueOnce(new ApiError(503, "OFFER_CHECK_UNAVAILABLE", "Unavailable"))
    .mockResolvedValueOnce(offer);
  render(view(auth(request as ApiRequest)));
  await screen.findByRole("alert");
  expect(screen.queryByText("This offer has expired.")).toBeNull();
  screen.getByRole("button", { name: "Retry" }).focus();
  await user.keyboard("{Enter}");
  await screen.findByText("Offer pending.");
});

it.each(["student", "administrator"] as const)("ignores a late response when switching from %s to the other role", async role => {
  let resolve!: (value: unknown) => void;
  const first = vi.fn<ApiRequest>().mockImplementation(() => new Promise(done => { resolve = done; }));
  const second = vi.fn<ApiRequest>().mockRejectedValue(new ApiError(404, "OFFER_NOT_FOUND", "Missing"));
  const rendered = render(view(auth(first as ApiRequest, role)));
  rendered.rerender(view(auth(second as ApiRequest, role === "student" ? "administrator" : "student", "2")));
  await screen.findByText("This offer is no longer available.");
  await act(async () => resolve(offer));
  expect(screen.queryByRole("heading", { name: "Resource 12" })).toBeNull();
  expect(first.mock.calls[0][1]?.signal?.aborted).toBe(true);
});

async function tick(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
  await act(async () => { await vi.advanceTimersByTimeAsync(10); });
}

it("expires on elapsed server time despite an incorrect computer clock", async () => {
  vi.useFakeTimers({ toFake: ["Date", "performance", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  vi.setSystemTime(new Date("2040-01-01T00:00:00Z"));
  const request = vi.fn<ApiRequest>().mockResolvedValue({ ...offer, serverTime: "2030-01-05T14:04:59Z" });
  render(view(auth(request as ApiRequest)));
  await tick();
  expect(screen.getByText("Offer pending.")).toBeTruthy();
  vi.setSystemTime(new Date("2020-01-01T00:00:00Z"));
  await tick(1_000);
  expect(screen.getByText("This offer has expired.")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(1);
});

it("retains old details with a warning after a failed refresh and retries", async () => {
  vi.useFakeTimers();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(offer)
    .mockRejectedValueOnce(new Error("Unavailable"))
    .mockResolvedValueOnce({ ...offer, status: "CLAIMED" });
  render(view(auth(request as ApiRequest)));
  await tick(); await tick(30_000);
  expect(screen.getByRole("alert").textContent).toContain("These details may be out of date.");
  expect(screen.getByRole("heading", { name: "Resource 12" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await tick();
  expect(screen.getByText("Offer already accepted.")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});
