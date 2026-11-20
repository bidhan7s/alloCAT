import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { AuthProvider } from "../auth/AuthProvider";
import { setAccessToken } from "../../lib/session";

describe.each(["student", "administrator"] as const)("%s notification refresh", role => {
  const profile = { id: "1", name: "Alex", email: "alex@example.com", role };
  const notice = { id: "42", eventId: "17", eventType: "BOOKING_CONFIRMED", payload: {}, createdAt: "2026-11-19T15:00:00Z", readAt: null };
  const page = (items = [notice]) => ({ items, limit: 20, offset: 0, hasMore: false, hasUnread: items.some(item => item.readAt === null) });
  const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
  function token(value = "test-token") {
    return json({ accessToken: value, tokenType: "bearer", expiresIn: 1800 });
  }
  function mount() {
    return render(<MemoryRouter initialEntries={["/notifications"]}><AuthProvider><App /></AuthProvider></MemoryRouter>);
  }
  function signIn() {
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: profile.email } });
    fireEvent.change(screen.getByLabelText("Password", { exact: true }), { target: { value: "secret password phrase" } });
    fireEvent.submit(screen.getByRole("button", { name: "Sign in" }).closest("form")!);
  }
  async function tick(ms = 0) {
    await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    // Sign-in mounts the page in a new render; flush its queued query update too.
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
  }
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { cleanup(); setAccessToken(null); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it.each(["network", 403, 500, 503] as const)("preserves notifications and the real signed-in session after a %s refresh failure, then retries", async failure => {
    const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
      .mockResolvedValueOnce(json(page()));
    if (failure === "network") fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    else fetchMock.mockResolvedValueOnce(json({ detail: { code: "UNAVAILABLE", message: "Request failed." } }, failure));
    fetchMock.mockResolvedValue(json(page([{ ...notice, id: "43", eventType: "OFFER_READY" }])));
    vi.stubGlobal("fetch", fetchMock);
    mount(); signIn(); await tick();
    expect(screen.getByRole("heading", { name: "Booking confirmed" })).toBeTruthy();
    expect(Boolean(screen.queryByText("Admin"))).toBe(role === "administrator");
    await tick(30_000);
    expect(screen.getByRole("alert").textContent).toContain("These updates may be out of date.");
    expect(screen.getByRole("heading", { name: "Booking confirmed" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    expect(screen.queryByText("No notifications yet.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await tick();
    expect(screen.getByRole("heading", { name: "Offer ready" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    expect(new Headers(fetchMock.mock.calls[4][1].headers).get("Authorization")).toBe("Bearer test-token");
  });

  it("clears private notifications and signs out when the current session receives 401", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
      .mockResolvedValueOnce(json(page()))
      .mockResolvedValueOnce(json({ detail: { code: "INVALID_TOKEN", message: "Please sign in again." } }, 401));
    vi.stubGlobal("fetch", fetchMock);
    mount(); signIn(); await tick();
    expect(screen.getByRole("heading", { name: "Booking confirmed" })).toBeTruthy();
    await tick(30_000);
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Booking confirmed" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  });

  it("discards a late old-session 401 and keeps the new account's notifications", async () => {
    let resolve!: (value: Response) => void;
    const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
      .mockResolvedValueOnce(json(page()))
      .mockImplementationOnce(() => new Promise<Response>(done => { resolve = done; }))
      .mockResolvedValueOnce(token("new-token"))
      .mockResolvedValueOnce(json({ ...profile, id: "2", role: role === "student" ? "administrator" : "student" }))
      .mockResolvedValue(json(page([{ ...notice, id: "43", eventType: "OFFER_READY" }])));
    vi.stubGlobal("fetch", fetchMock);
    mount(); signIn(); await tick(); await tick(30_000);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await tick();
    signIn(); await tick();
    expect(screen.getByRole("heading", { name: "Offer ready" })).toBeTruthy();
    await act(async () => resolve(json({ detail: { code: "INVALID_TOKEN", message: "Old session expired." } }, 401)));
    await tick();
    expect(screen.getByRole("heading", { name: "Offer ready" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Booking confirmed" })).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
  });
});
