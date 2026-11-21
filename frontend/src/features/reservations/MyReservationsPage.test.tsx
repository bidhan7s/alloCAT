import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApiRequest } from "../../api";
import App from "../../App";
import { AuthContext, type AuthState } from "../auth/context";
import { AuthProvider } from "../auth/AuthProvider";
import type { PersonalReservation } from "./api";
import { formatTimeRange } from "./format";
import { MyReservationsPage } from "./MyReservationsPage";
import { getAccessToken } from "../../lib/session";

const reservation: PersonalReservation = {
  checkinDeadline: null,
  id: "17", resourceId: "3",
  resource: { id: "3", name: "Study room", kind: "ROOM", location: "Library" },
  startTime: new Date(Date.now() + 60_000).toISOString(),
  endTime: new Date(Date.now() + 3_600_000).toISOString(), status: "CONFIRMED",
};

function mount(
  request: (path: string, options?: RequestInit) => Promise<unknown>,
  access: "page" | "student" | "administrator" | "anonymous" = "page",
  initialPath = "/my-reservations",
) {
  const auth: AuthState = {
    user: access === "anonymous" ? null : {
      id: "1", name: "Student", email: "student@example.com",
      role: access === "administrator" ? "administrator" : "student",
    },
    status: access === "anonymous" ? "anonymous" : "authenticated", message: "",
    request: async <T,>(path: string, options?: RequestInit) => await request(path, options) as T,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
  };
  return render(<MemoryRouter initialEntries={[initialPath]}><AuthContext.Provider value={auth}>
    {access === "page" ? <MyReservationsPage /> : <App />}
  </AuthContext.Provider></MemoryRouter>);
}

beforeEach(() => {
  // jsdom has no native dialog methods. Real-browser checks cover Escape and focus trapping.
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { configurable: true, value: function (this: HTMLDialogElement) { this.open = true; } },
    close: { configurable: true, value: function (this: HTMLDialogElement) {
      if (!this.open) return;
      this.open = false;
      this.dispatchEvent(new Event("close"));
    } },
  });
});

afterEach(() => {
  cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers();
  Reflect.deleteProperty(HTMLDialogElement.prototype, "showModal");
  Reflect.deleteProperty(HTMLDialogElement.prototype, "close");
});

it.each(["student", "administrator"] as const)("opens the shared page and navigation link for %s", async role => {
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [] });
  mount(request, role);
  await screen.findByText("No reservations yet.");
  expect(screen.getByRole("link", { name: "My Reservations" }).getAttribute("aria-current")).toBe("page");
  expect(request).toHaveBeenCalledWith("/v1/reservations", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("keeps administrator access to My Waitlists blocked", () => {
  const request = vi.fn<ApiRequest>();
  mount(request, "administrator", "/my-waitlists");
  expect(screen.getByRole("heading", { name: "No access" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "My Waitlists" })).toBeNull();
  expect(screen.getByRole("link", { name: "My Reservations" })).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
});

it("redirects an anonymous direct URL to login without requesting reservations", () => {
  const request = vi.fn<ApiRequest>();
  mount(request, "anonymous");
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "My Reservations" })).toBeNull();
  expect(request).not.toHaveBeenCalled();
});

it("shows loading followed by a successful empty list and a catalog link", async () => {
  let resolve!: (value: { items: PersonalReservation[] }) => void;
  const request = vi.fn<ApiRequest>().mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  mount(request);
  expect(screen.getByRole("status").textContent).toContain("Loading reservations");
  expect(screen.queryByText("No reservations yet.")).toBeNull();
  await act(async () => resolve({ items: [] }));
  await screen.findByText("No reservations yet.");
  expect(screen.getByRole("link", { name: "Browse catalog" }).getAttribute("href")).toBe("/resources");
});

it("retries a failed load and displays a reservation with missing resource details", async () => {
  const request = vi.fn<ApiRequest>()
    .mockRejectedValueOnce(new Error("Service unavailable"))
    .mockResolvedValueOnce({ items: [{ ...reservation, resource: null }] });
  mount(request);
  expect((await screen.findByRole("alert")).textContent).toContain("Service unavailable");
  expect(screen.queryByText("No reservations yet.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByRole("heading", { name: "Resource 3" });
  expect(screen.getByText("Resource details are unavailable.")).toBeTruthy();
});

it("shows a no-show reservation without a cancel button", async () => {
  const noShowReservation = { ...reservation, status: "NO_SHOW" };
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [noShowReservation] });
  mount(request);

  const card = (await screen.findByRole("heading", { name: "Study room" })).closest("article");
  expect(card).toBeTruthy();
  expect(within(card!).getByText("No-show")).toBeTruthy();
  expect(within(card!).getByRole("time").textContent).toBe(
    formatTimeRange(noShowReservation.startTime, noShowReservation.endTime),
  );
  expect(within(card!).queryByRole("button", { name: /Cancel reservation/ })).toBeNull();
});

it.each(["student", "administrator"] as const)("uses the shared cancellation controls for %s without duplicate requests", async role => {
  const user = userEvent.setup();
  let resolve!: (value: { id: string; status: string; cancelledAt: string; releasedAt: string }) => void;
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce({ items: [reservation, { ...reservation, id: "18", status: "ACTIVE" }] })
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }))
    .mockResolvedValueOnce({ items: [{ ...reservation, status: "CANCELLED", resource: { ...reservation.resource!, location: "Updated library" } }, { ...reservation, id: "18", status: "ACTIVE" }] });
  mount(request, role);
  const button = await screen.findByRole("button", { name: "Cancel reservation for Study room" });
  const feedback = within(button.closest("article")!).getByRole("status");
  expect(feedback.textContent).toBe("");
  await user.click(button);
  expect(request).toHaveBeenCalledTimes(1);
  const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel reservation" });
  await user.dblClick(confirm);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect((confirm as HTMLButtonElement).disabled).toBe(true);
  const escape = new Event("cancel", { cancelable: true });
  fireEvent(screen.getByRole("dialog"), escape);
  expect(escape.defaultPrevented).toBe(true);
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(request).toHaveBeenLastCalledWith("/v1/reservations/17/cancel", { method: "POST" });
  await act(async () => resolve({ id: "17", status: "CANCELLED", cancelledAt: new Date().toISOString(), releasedAt: new Date().toISOString() }));
  await screen.findByText("Cancelled");
  expect(feedback.textContent).toBe("Reservation cancelled. The reserved time has been released.");
  expect(feedback.isConnected).toBe(true);
  expect(screen.getAllByText("Reservation cancelled. The reserved time has been released.")).toHaveLength(1);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("Checked in")).toBeTruthy();
  expect(screen.getByText("Room · Updated library")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(3);
  expect(request).toHaveBeenLastCalledWith("/v1/reservations", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(screen.queryByRole("button", { name: /Cancel reservation/ })).toBeNull();
});

it("keeps the confirmed reservation and offers another attempt after cancellation fails", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce({ items: [reservation] })
    .mockRejectedValueOnce(new Error("Please try again."))
    .mockResolvedValueOnce({ items: [reservation] });
  mount(request);
  await user.click(await screen.findByRole("button", { name: "Cancel reservation for Study room" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel reservation" }));
  expect((await screen.findByRole("alert")).textContent).toContain("We couldn't confirm cancellation. Please try again.");
  expect(screen.queryByText(/Choose Cancel reservation to try again/)).toBeNull();
  expect(screen.queryByText("Reservation cancelled. The reserved time has been released.")).toBeNull();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("Confirmed")).toBeTruthy();
  await waitFor(() => expect((screen.getByRole("button", { name: /Cancel reservation for/ }) as HTMLButtonElement).disabled).toBe(false));
  await user.click(screen.getByRole("button", { name: "Cancel reservation for Study room" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(3);
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep reservation" }));
  expect(screen.getByText("Confirmed")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(3);
});

it.each([
  ["student", "network"], ["student", 500], ["student", 503],
  ["administrator", "network"], ["administrator", 500], ["administrator", 503],
] as const)("keeps %s signed in after a %s cancellation failure and retries with the same token", async (role, failure) => {
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json" },
  });
  const fetchMock = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(json({ accessToken: "test-token", tokenType: "bearer", expiresIn: 1800 }))
    .mockResolvedValueOnce(json({ id: "1", name: "Student", email: "student@example.com", role }))
    .mockResolvedValueOnce(json({ items: [reservation] }));
  if (failure === "network") fetchMock.mockRejectedValueOnce(new TypeError("offline"));
  else fetchMock.mockResolvedValueOnce(json({ detail: { code: "SERVICE_UNAVAILABLE", message: "Please try again." } }, failure));
  fetchMock
    .mockResolvedValueOnce(json({ items: [reservation] }))
    .mockResolvedValueOnce(json({ id: "17", status: "CANCELLED", cancelledAt: new Date().toISOString(), releasedAt: new Date().toISOString() }))
    .mockResolvedValueOnce(json({ items: [{ ...reservation, status: "CANCELLED" }] }));
  vi.stubGlobal("fetch", fetchMock);
  render(<MemoryRouter initialEntries={["/my-reservations"]}><AuthProvider><App /></AuthProvider></MemoryRouter>);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Email"), "student@example.com");
  await user.type(screen.getByLabelText("Password", { exact: true }), "Example test password 2026!");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await user.click(await screen.findByRole("button", { name: "Cancel reservation for Study room" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel reservation" }));
  expect((await screen.findByRole("alert")).textContent).toContain("We couldn't confirm cancellation.");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
  expect(getAccessToken()).toBe("test-token");
  expect(screen.queryByLabelText("Email")).toBeNull();
  expect(screen.getByText("Confirmed")).toBeTruthy();
  expect(screen.queryByText("Reservation cancelled. The reserved time has been released.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Cancel reservation for Study room" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(fetchMock).toHaveBeenCalledTimes(5);
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel reservation" }));
  await screen.findByText("Reservation cancelled. The reserved time has been released.");
  expect(screen.getByText("Cancelled")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(7);
  // Recovery must reuse the original credential, without another login.
  expect(getAccessToken()).toBe("test-token");
  const cancellationCalls = fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/17/cancel"));
  expect(cancellationCalls).toHaveLength(2);
  for (const [, options] of cancellationCalls) {
    expect(new Headers(options?.headers).get("Authorization")).toBe("Bearer test-token");
  }
  expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/auth/login"))).toHaveLength(1);
});

it.each(["success", "error"] as const)("uses the existing page warning and GET-only Retry when refreshing after cancellation %s fails", async outcome => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [reservation] });
  if (outcome === "success") request.mockResolvedValueOnce({ id: "17", status: "CANCELLED", cancelledAt: new Date().toISOString(), releasedAt: new Date().toISOString() });
  else request.mockRejectedValueOnce(new Error("Connection lost."));
  request
    .mockRejectedValueOnce(new Error("List service unavailable."))
    .mockResolvedValueOnce({ items: [{ ...reservation, status: "CANCELLED" }] });
  mount(request);
  await user.click(await screen.findByRole("button", { name: "Cancel reservation for Study room" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel reservation" }));
  await screen.findByText(/The information below may be out of date/);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("heading", { name: "Study room" })).toBeTruthy();
  expect(screen.getByText(outcome === "success" ? "Cancelled" : "Confirmed")).toBeTruthy();
  if (outcome === "success") {
    expect(screen.getByText("Reservation cancelled. The reserved time has been released.")).toBeTruthy();
    expect(screen.queryByText(/We couldn't confirm cancellation/)).toBeNull();
  } else {
    expect(screen.getByText(/We couldn't confirm cancellation/)).toBeTruthy();
    expect(screen.queryByText("Reservation cancelled. The reserved time has been released.")).toBeNull();
  }
  await user.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("Cancelled");
  await waitFor(() => expect(screen.queryByText(/The information below may be out of date/)).toBeNull());
  expect(screen.queryByText(/We couldn't confirm cancellation/)).toBeNull();
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/v1/reservations", "/v1/reservations/17/cancel", "/v1/reservations", "/v1/reservations",
  ]);
  expect(request).toHaveBeenLastCalledWith("/v1/reservations", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("discovers a server-side cancellation by refreshing after the cancellation response is lost", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce({ items: [reservation] })
    .mockRejectedValueOnce(new Error("Connection lost."))
    .mockResolvedValueOnce({ items: [{ ...reservation, status: "CANCELLED" }] });
  mount(request);
  await user.click(await screen.findByRole("button", { name: "Cancel reservation for Study room" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel reservation" }));
  await screen.findByText("Cancelled");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByText("Confirmed")).toBeNull();
  expect(screen.queryByText(/We couldn't confirm cancellation/)).toBeNull();
  expect(screen.queryByRole("button", { name: /Cancel reservation/ })).toBeNull();
  expect(screen.queryByText(/The information below may be out of date/)).toBeNull();
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/v1/reservations", "/v1/reservations/17/cancel", "/v1/reservations",
  ]);
});

it("shows the reservation details and keeps the reservation without sending cancellation", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValue({ items: [reservation] });
  mount(request);
  const trigger = await screen.findByRole("button", { name: "Cancel reservation for Study room" });
  await user.click(trigger);
  const dialog = screen.getByRole("dialog", { name: "Cancel this reservation?" });
  expect(dialog.textContent).toContain("Study room");
  expect(dialog.textContent).toContain("will release the reserved time");
  expect(within(dialog).getByText(/AM|PM/)).toBeTruthy();
  const keep = within(dialog).getByRole("button", { name: "Keep reservation" });
  expect(document.activeElement).toBe(keep);
  expect(request).toHaveBeenCalledTimes(1);
  const escape = new Event("cancel", { cancelable: true });
  fireEvent(dialog, escape);
  expect(escape.defaultPrevented).toBe(false);
  await user.click(keep);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement).toBe(trigger);
  expect(screen.getByText("Confirmed")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(1);
});

it("confirms only the chosen reservation when multiple cards are shown", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce({ items: [reservation, { ...reservation, id: "18", resourceId: "4", resource: null }] })
    .mockResolvedValueOnce({ id: "18", status: "CANCELLED", cancelledAt: new Date().toISOString(), releasedAt: new Date().toISOString() })
    .mockResolvedValueOnce({ items: [reservation, { ...reservation, id: "18", resourceId: "4", resource: null, status: "CANCELLED" }] });
  mount(request);
  await user.click(await screen.findByRole("button", { name: "Cancel reservation for Resource 4" }));
  const dialog = screen.getByRole("dialog", { name: "Cancel this reservation?" });
  expect(dialog.textContent).toContain("Resource 4");
  await user.click(within(dialog).getByRole("button", { name: "Cancel reservation" }));
  await screen.findByText("Cancelled");
  expect(request).toHaveBeenNthCalledWith(2, "/v1/reservations/18/cancel", { method: "POST" });
  expect(screen.getByRole("button", { name: "Cancel reservation for Study room" })).toBeTruthy();
});

it("closes an open confirmation when the reservation reaches its start time", async () => {
  vi.useFakeTimers();
  const start = Date.now() + 60_000;
  const request = vi.fn<ApiRequest>().mockResolvedValue({ items: [{ ...reservation, startTime: new Date(start).toISOString() }] });
  mount(request);
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  fireEvent.click(screen.getByRole("button", { name: /Cancel reservation for/ }));
  expect(screen.getByRole("dialog")).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button", { name: /Cancel reservation for/ })).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Study room" }));
  expect(request).toHaveBeenCalledTimes(1);
});

it("removes the cancel action when the start time arrives without reloading the page", async () => {
  vi.useFakeTimers();
  const start = Date.now() + 60_000;
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [{ ...reservation, startTime: new Date(start).toISOString() }] });
  mount(request);
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(screen.getByRole("button", { name: /Cancel reservation for/ })).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(screen.queryByRole("button", { name: /Cancel reservation for/ })).toBeNull();
});

it("shows Check in at exact start and removes it at the stored deadline without reloading", async () => {
  vi.useFakeTimers();
  const start = Date.now() + 60_000;
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [{
    ...reservation,
    startTime: new Date(start).toISOString(),
    checkinDeadline: new Date(start + 23 * 60_000).toISOString(),
  }] });
  mount(request);
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(screen.queryByRole("link", { name: "Check in" })).toBeNull();
  await act(async () => { await vi.advanceTimersByTimeAsync(59_999); });
  expect(screen.getByRole("link", { name: "Check in" }).getAttribute("href"))
    .toBe("/check-in?reservationId=17");
  await act(async () => { await vi.advanceTimersByTimeAsync(23 * 60_000 - 1); });
  expect(screen.getByRole("link", { name: "Check in" })).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(screen.queryByRole("link", { name: "Check in" })).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it("links two eligible room cards to their own exact string IDs and excludes equipment", async () => {
  const startTime = new Date(Date.now() - 60_000).toISOString();
  const checkinDeadline = new Date(Date.now() + 22 * 60_000).toISOString();
  const room = { ...reservation, startTime, checkinDeadline };
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [
    { ...room, id: "9007199254740993" },
    { ...room, id: "9223372036854775807" },
    { ...room, id: "19", resource: { ...reservation.resource!, kind: "EQUIPMENT" } },
  ] });
  mount(request);
  await screen.findAllByRole("heading", { name: "Study room" });
  const cards = screen.getAllByRole("article");
  expect(within(cards[0]).getByRole("link", { name: "Check in" }).getAttribute("href"))
    .toBe("/check-in?reservationId=9007199254740993");
  expect(within(cards[1]).getByRole("link", { name: "Check in" }).getAttribute("href"))
    .toBe("/check-in?reservationId=9223372036854775807");
  expect(within(cards[2]).queryByRole("link", { name: "Check in" })).toBeNull();
  expect(screen.getAllByRole("link", { name: "Check in" })).toHaveLength(2);
});
