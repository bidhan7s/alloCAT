import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { NotificationAlerts } from "./NotificationAlerts";

const notice = (id: string, readAt: string | null = null) => ({
  id, eventType: "BOOKING_CONFIRMED", eventId: "17", payload: {},
  createdAt: "2026-11-19T15:00:00Z", readAt,
});
const page = (...items: ReturnType<typeof notice>[]) => ({ items, limit: 20, offset: 0, hasMore: false });
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

function auth(request: ApiRequest, id: string | null = "1"): AuthState {
  return {
    user: id ? { id, name: "User", email: "user@example.com", role: "student" } : null,
    status: id ? "authenticated" : "anonymous", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
}
function view(value: AuthState) {
  return <MemoryRouter><AuthContext.Provider value={value}><NotificationAlerts /></AuthContext.Provider></MemoryRouter>;
}
async function tick(ms = 0) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }

it("does not alert for old notifications and dismisses a new popup after five seconds without marking read", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page(notice("41"))).mockResolvedValue(page(notice("42"), notice("41")));
  render(view(auth(request as ApiRequest)));
  await tick();
  expect(screen.queryByLabelText("New notification")).toBeNull();
  await tick(30_000);
  expect(screen.getByLabelText("New notification")).toBeTruthy();
  expect(screen.getByRole("link", { name: "View notifications" }).getAttribute("href")).toBe("/notifications");
  await tick(5_000);
  expect(screen.queryByLabelText("New notification")).toBeNull();
  await tick(25_000);
  expect(screen.queryByLabelText("New notification")).toBeNull();
  expect(request.mock.calls.every(([, options]) => !options?.method)).toBe(true);

});

it("pauses auto-dismissal while keyboard focus is inside the popup and permits dismissal", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
  render(view(auth(request as ApiRequest)));
  await tick(); await tick(30_000);
  act(() => screen.getByRole("button", { name: "Dismiss" }).focus());
  await tick(10_000);
  expect(screen.getByLabelText("New notification")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByLabelText("New notification")).toBeNull();
});

it("does not replay notifications after a failed check or when older items reappear", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page(notice("42")))
    .mockRejectedValueOnce(new Error("Unavailable")).mockResolvedValueOnce(page(notice("41")))
    .mockResolvedValue(page(notice("43", "2026-11-19T16:00:00Z")));
  render(view(auth(request as ApiRequest)));
  await tick(); await tick(90_000);
  expect(screen.queryByLabelText("New notification")).toBeNull();
});

it("ignores a late old-account response and establishes a new account baseline", async () => {
  let resolve!: (value: unknown) => void;
  const first = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  const second = vi.fn<ApiRequest>().mockResolvedValue(page(notice("43")));
  const rendered = render(view(auth(first as ApiRequest)));
  await tick(); await tick(30_000);
  rendered.rerender(view(auth(second as ApiRequest, "2")));
  await act(async () => resolve(page(notice("42"))));
  await tick();
  expect(first.mock.calls[1][1]?.signal?.aborted).toBe(true);
  expect(screen.queryByLabelText("New notification")).toBeNull();
});

it("does not alert for expired offers", async () => {
  const expired = { ...notice("42"), eventType: "OFFER_READY", payload: { expiresAt: "2000-01-01T00:00:00Z" } };
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue({ ...page(), items: [expired] });
  render(view(auth(request as ApiRequest)));
  await tick(); await tick(30_000);
  expect(screen.queryByLabelText("New notification")).toBeNull();
});

it("does not request notifications while signed out or overlap a slow check", async () => {
  const request = vi.fn<ApiRequest>().mockImplementation(() => new Promise(() => {}));
  const rendered = render(view(auth(request as ApiRequest, null)));
  await tick(30_000);
  expect(request).not.toHaveBeenCalled();
  rendered.rerender(view(auth(request as ApiRequest)));
  await tick(90_000);
  expect(request).toHaveBeenCalledTimes(1);
});

it("signals new notifications once and keeps a background popup until the user returns", async () => {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  const listener = vi.fn();
  window.addEventListener("allocat:notification-arrived", listener);
  try {
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
    render(view(auth(request as ApiRequest)));
    await tick(); await tick(60_000);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("New notification")).toBeTruthy();
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    fireEvent(document, new Event("visibilitychange"));
    await tick(5_000);
    expect(screen.queryByLabelText("New notification")).toBeNull();
  } finally {
    window.removeEventListener("allocat:notification-arrived", listener);
  }
});
