import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";


import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { AccountNavigation } from "../auth/AccountNavigation";
import { NotificationAlerts } from "./NotificationAlerts";
import { NotificationStatusProvider } from "./NotificationStatus";

const notice = { id: "42", eventId: "17", eventType: "BOOKING_CONFIRMED", payload: {}, createdAt: "2026-11-19T15:00:00Z", readAt: null };
const page = (hasUnread?: unknown) => ({ items: [], limit: 20, offset: 0, hasMore: false, hasUnread });

function auth(request: ApiRequest, id: string | null = "1", role: "student" | "administrator" = "student"): AuthState {
  return {
    user: id ? { id, name: "User", email: "user@example.com", role } : null,
    status: id ? "authenticated" : "anonymous", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
}
function view(value: AuthState) {
  return <MemoryRouter initialEntries={["/notifications"]}><AuthContext.Provider value={value}>
    <NotificationStatusProvider>
      <AccountNavigation items={[{ to: "/notifications", label: "Notifications" }]} />
      <NotificationAlerts />
    </NotificationStatusProvider>
  </AuthContext.Provider></MemoryRouter>;
}
async function tick(ms = 0) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

it.each(["student", "administrator"] as const)("uses the server answer even when the loaded page is empty for %s", async role => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(page(true));
  render(view(auth(request as ApiRequest, "1", role)));
  await tick();
  const link = screen.getByRole("link", { name: "Notifications" });
  expect(link.querySelector('[title="Unread notifications"]')).toBeTruthy();
  const description = document.getElementById(link.getAttribute("aria-describedby")!);
  expect(description?.textContent).toBe("Unread notifications");
});

it.each([undefined, "false"])("shows unknown rather than guessing from loaded items when hasUnread is %s", async hasUnread => {
  const request = vi.fn<ApiRequest>().mockResolvedValue({ ...page(hasUnread), items: [notice] });
  render(view(auth(request as ApiRequest)));
  await tick();
  expect(screen.getByText("Unread status unavailable")).toBeTruthy();
  expect(screen.queryByTitle("Unread notifications")).toBeNull();
});

it("clears the dot only when the server confirms false and shows unknown after a failure", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page(true)).mockResolvedValueOnce(page(false)).mockRejectedValueOnce(new Error("Unavailable"));
  render(view(auth(request as ApiRequest)));
  await tick();
  expect(screen.getByTitle("Unread notifications")).toBeTruthy();
  await tick(30_000);
  expect(screen.getByText("No unread notifications")).toBeTruthy();
  await tick(30_000);
  expect(screen.getByText("Unread status unavailable")).toBeTruthy();
});

it("discards an old account's late status response and clears status on sign-out", async () => {
  let resolve!: (value: unknown) => void;
  const first = vi.fn<ApiRequest>().mockImplementation(() => new Promise(done => { resolve = done; }));
  const second = vi.fn<ApiRequest>().mockResolvedValue(page(false));
  const rendered = render(view(auth(first as ApiRequest)));
  rendered.rerender(view(auth(second as ApiRequest, "2")));
  await tick();
  await act(async () => resolve(page(true)));
  expect(screen.getByText("No unread notifications")).toBeTruthy();
  rendered.rerender(view(auth(second as ApiRequest, null)));
  expect(screen.queryByRole("link", { name: "Notifications" })).toBeNull();
});

