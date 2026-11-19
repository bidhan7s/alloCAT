import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import App from "../../App";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { AccountNavigation } from "../auth/AccountNavigation";
import { NotificationAlerts } from "./NotificationAlerts";
import { NotificationStatusProvider } from "./NotificationStatus";
import { useNotificationStatus } from "./statusContext";

const notice = { id: "42", eventId: "17", eventType: "BOOKING_CONFIRMED", payload: {}, createdAt: "2026-11-19T15:00:00Z", readAt: null };
const page = (hasUnread?: unknown) => ({ items: [], limit: 20, offset: 0, hasMore: false, hasUnread });

function auth(request: ApiRequest, id: string | null = "1", role: "student" | "administrator" = "student"): AuthState {
  return {
    user: id ? { id, name: "User", email: "user@example.com", role } : null,
    status: id ? "authenticated" : "anonymous", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
}
function view(value: AuthState, fullPage = false) {
  return <MemoryRouter initialEntries={["/notifications"]}><AuthContext.Provider value={value}>
    <NotificationStatusProvider>
      {fullPage ? <App /> : <AccountNavigation items={[{ to: "/notifications", label: "Notifications" }]} />}
      <NotificationAlerts /><RefreshButton />
    </NotificationStatusProvider>
  </AuthContext.Provider></MemoryRouter>;
}
async function tick(ms = 0) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }
function RefreshButton() {
  const { refreshUnread } = useNotificationStatus();
  return <button onClick={refreshUnread}>Refresh unread</button>;
}
function marked() { fireEvent.click(screen.getByRole("button", { name: "Refresh unread" })); }
beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

it("refreshes after mark-read without letting an older in-flight response replace the result", async () => {
  let resolve!: (value: unknown) => void;
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page(true))
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }))
    .mockResolvedValue(page(false));
  render(view(auth(request as ApiRequest)));
  await tick(); await tick(30_000);
  marked();
  expect(screen.getByText("Unread status unavailable")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(2);
  await act(async () => resolve(page(true)));
  await tick();
  expect(request).toHaveBeenCalledTimes(3);
  expect(screen.getByText("No unread notifications")).toBeTruthy();
});

it("requests an authoritative status after successful mark-read rather than counting the current page", async () => {
  let read = false;
  const request = vi.fn().mockImplementation(async (_path: string, options?: RequestInit) => {
    if (options?.method === "PATCH") {
      read = true;
      return { ...notice, readAt: "2026-11-19T16:00:00Z" };
    }
    // The server still reports an unread item on a different page.
    return { ...page(true), items: [{ ...notice, readAt: read ? "2026-11-19T16:00:00Z" : null }] };
  });
  render(view(auth(request as ApiRequest), true));
  await tick();
  const before = request.mock.calls.length;
  fireEvent.click(screen.getByRole("button", { name: "Mark as read" }));
  await tick();
  expect(request.mock.calls.length).toBe(before + 2);
  expect(screen.getByText("Read")).toBeTruthy();
  expect(screen.getByTitle("Unread notifications")).toBeTruthy();
});
