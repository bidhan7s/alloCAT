import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { BrowserNotifications } from "./BrowserNotifications";
import { NotificationAlerts } from "./NotificationAlerts";

let permission: NotificationPermission;
let requestPermission: ReturnType<typeof vi.fn>;
let displayed: Array<{ close: ReturnType<typeof vi.fn> }>;
let browserNotification: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.useFakeTimers();
  permission = "default";
  displayed = [];
  requestPermission = vi.fn(async () => { permission = "granted"; return permission; });
  browserNotification = vi.fn(function () {
    const alert = { close: vi.fn() };
    displayed.push(alert);
    return alert;
  });
  Object.defineProperty(browserNotification, "permission", { get: () => permission });
  Object.assign(browserNotification, { requestPermission });
  vi.stubGlobal("Notification", browserNotification);
  vi.stubGlobal("isSecureContext", true);
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe.each(["student", "administrator"] as const)("%s browser notifications", role => {
  function auth(request: ApiRequest = vi.fn() as unknown as ApiRequest, id: string | null = "1", accountRole = role): AuthState {
    return {
      user: id ? { id, name: "User", email: "user@example.com", role: accountRole } : null,
      status: id ? "authenticated" : "anonymous", message: "", request,
      signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
    };
  }
  function view(value = auth(), path = "/notifications", withPopup = false) {
    return <MemoryRouter initialEntries={[path]}><AuthContext.Provider value={value}>
      <BrowserNotifications />{withPopup && <NotificationAlerts />}
    </AuthContext.Provider></MemoryRouter>;
  }
  async function tick(ms = 0) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }
  function arrived() { act(() => { window.dispatchEvent(new Event("allocat:notification-arrived")); }); }

  it("asks for permission only after clicking Enable", async () => {
    render(view());
    expect(requestPermission).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Enable browser notifications" }));
    await tick();
    expect(requestPermission).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Browser notifications are enabled/)).toBeTruthy();
  });

  it.each(["denied", "unsupported", "insecure"])("explains the fallback when browser alerts are %s", state => {
    if (state === "denied") permission = "denied";
    if (state === "unsupported") vi.stubGlobal("Notification", undefined);
    if (state === "insecure") vi.stubGlobal("isSecureContext", false);
    render(view());
    expect(screen.queryByRole("button", { name: "Enable browser notifications" })).toBeNull();
    expect(screen.getByText(/in-app popups still work/i)).toBeTruthy();
  });

  it("allows another attempt when permission is dismissed or fails", async () => {
    requestPermission.mockResolvedValueOnce("default").mockRejectedValueOnce(new Error("Unavailable"));
    render(view());
    fireEvent.click(screen.getByRole("button", { name: "Enable browser notifications" }));
    await tick();
    fireEvent.click(screen.getByRole("button", { name: "Enable browser notifications" }));
    await tick();
    expect(screen.getByText(/We couldn't enable browser notifications/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Enable browser notifications" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows a generic browser alert on other pages when permission is granted and the tab is hidden", () => {
    permission = "granted";
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    const state = auth();
    render(view(state, "/resources"));
    arrived();
    expect(browserNotification).toHaveBeenCalledExactlyOnceWith("Allocat", {
      body: "You have new booking updates. Open Allocat to view your notifications.", tag: "allocat-booking-update",
    });
    expect(state.request).not.toHaveBeenCalled();
  });

  it("does not show desktop alerts in the foreground or without permission", () => {
    permission = "granted";
    render(view());
    arrived();
    permission = "denied";
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    arrived();
    expect(browserNotification).not.toHaveBeenCalled();
  });

  it("closes old alerts on account changes and stops listening on sign-out", () => {
    permission = "granted";
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    const rendered = render(view());
    arrived();
    rendered.rerender(view(auth(undefined, "2", role === "student" ? "administrator" : "student")));
    expect(displayed[0].close).toHaveBeenCalled();
    arrived();
    rendered.rerender(view(auth(undefined, null)));
    expect(displayed[1].close).toHaveBeenCalled();
    arrived();
    expect(browserNotification).toHaveBeenCalledTimes(2);
  });

  it("uses the popup's checks and keeps its fallback if desktop display throws", async () => {
    permission = "granted";
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    browserNotification.mockImplementation(() => { throw new Error("Unsupported"); });
    const page = { items: [], limit: 20, offset: 0, hasMore: false, hasUnread: false };
    const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page).mockResolvedValue({
      ...page, hasUnread: true, items: [{ id: "42", readAt: null, eventType: "BOOKING_CONFIRMED", payload: {} }],
    });
    render(view(auth(request as ApiRequest), "/notifications", true));
    await tick(); await tick(30_000);
    expect(browserNotification).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("New notification")).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(2);
  });
});
