import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { NotificationAlerts } from "./NotificationAlerts";

const notice = (id: string, readAt: string | null = null) => ({
  id, eventType: "BOOKING_CONFIRMED", eventId: "17", payload: {},
  createdAt: "2026-11-19T15:00:00Z", readAt,
});
const page = (...items: ReturnType<typeof notice>[]) => ({ items, limit: 20, offset: 0, hasMore: false, hasUnread: items.some(item => item.readAt === null) });
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe.each(["student", "administrator"] as const)("%s notification popups", role => {
  function auth(request: ApiRequest, id: string | null = "1", accountRole = role): AuthState {
    return {
      user: id ? { id, name: "User", email: "user@example.com", role: accountRole } : null,
      status: id ? "authenticated" : "anonymous", message: "", request,
      signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
    };
  }
  function view(value: AuthState, showHeading = false) {
    return <MemoryRouter><AuthContext.Provider value={value}>
      <button type="button">Continue working</button>
      <Link to="/notifications">Notifications</Link>
      {showHeading && <h1 id="notifications-title" tabIndex={-1}>Notifications page</h1>}
      <NotificationAlerts />
    </AuthContext.Provider></MemoryRouter>;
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
    rendered.rerender(view(auth(second as ApiRequest, "2", role === "student" ? "administrator" : "student")));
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

  it.each(["Escape", "Enter"])("returns focus to the previous control when dismissing with %s", async key => {
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
    render(view(auth(request as ApiRequest)));
    const previous = screen.getByRole("button", { name: "Continue working" });
    act(() => previous.focus());
    await tick(); await tick(30_000);
    expect(document.activeElement).toBe(previous);
    vi.useRealTimers();
    const user = userEvent.setup();
    act(() => screen.getByRole("button", { name: "Dismiss" }).focus());
    await user.keyboard(`{${key}}`);
    expect(screen.queryByLabelText("New notification")).toBeNull();
    expect(document.activeElement).toBe(previous);
  });

  it("does not move focus when a popup times out while the user works elsewhere", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
    render(view(auth(request as ApiRequest)));
    const previous = screen.getByRole("button", { name: "Continue working" });
    act(() => previous.focus());
    await tick(); await tick(30_000); await tick(5_000);
    expect(screen.queryByLabelText("New notification")).toBeNull();
    expect(document.activeElement).toBe(previous);
  });

  it("keeps the popup open when the mouse leaves but keyboard focus is still inside", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
    render(view(auth(request as ApiRequest)));
    await tick(); await tick(30_000);
    const popup = screen.getByLabelText("New notification");
    fireEvent.mouseEnter(popup);
    act(() => screen.getByRole("button", { name: "Dismiss" }).focus());
    fireEvent.mouseLeave(popup);
    await tick(10_000);
    expect(screen.getByLabelText("New notification")).toBeTruthy();
  });

  it("falls back to Notifications when the previous control can no longer receive focus", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
    render(view(auth(request as ApiRequest)));
    const previous = screen.getByRole("button", { name: "Continue working" });
    act(() => previous.focus());
    await tick(); await tick(30_000);
    act(() => screen.getByRole("button", { name: "Dismiss" }).focus());
    (previous as HTMLButtonElement).disabled = true;
    fireEvent.keyDown(screen.getByRole("button", { name: "Dismiss" }), { key: "Escape" });
    expect(document.activeElement).toBe(screen.getByRole("link", { name: "Notifications" }));
  });

  it("focuses the heading when View notifications is activated with the page already open", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page()).mockResolvedValue(page(notice("42")));
    render(view(auth(request as ApiRequest), true));
    await tick(); await tick(30_000);
    vi.useRealTimers();
    const user = userEvent.setup();
    act(() => screen.getByRole("link", { name: "View notifications" }).focus());
    await user.keyboard("{Enter}");
    expect(screen.queryByLabelText("New notification")).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Notifications page" }));
  });
});
