import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { apiBaseUrl } from "../../api";
import App from "../../App";
import { AuthContext, type AuthState } from "../auth/context";
import { AuthProvider } from "../auth/AuthProvider";
import { ApiError } from "../auth/api";
import { setAccessToken } from "../../lib/session";
import { MyWaitlistsPage } from "./MyWaitlistsPage";
import { waitlistLink, type WaitlistEntry } from "./api";

const profile = { id: "7", name: "Alex", email: "alex@example.com", role: "student" as const };
const tomorrow = new Date();
tomorrow.setDate(tomorrow.getDate() + 1);
tomorrow.setHours(10, 0, 0, 0);
const entry: WaitlistEntry = {
  id: "9007199254740993", resourceId: "3", desiredStart: tomorrow.toISOString(),
  desiredEnd: new Date(tomorrow.getTime() + 3_600_000).toISOString(),
  status: "WAITING", createdAt: new Date().toISOString(), position: 2,
};
const selectedPath = waitlistLink("3", "Study Room", entry.desiredStart, entry.desiredEnd);
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const offersPath = "/v1/reservations/offers";

function mount(request: (path: string, options?: RequestInit) => Promise<unknown>, path = selectedPath,
  access: "page" | "student" | "administrator" | "anonymous" = "page") {
  const auth: AuthState = {
    user: access === "anonymous" ? null : { ...profile, role: access === "administrator" ? "administrator" : "student" },
    status: access === "anonymous" ? "anonymous" : "authenticated", message: "",
    request: async <T,>(url: string, options?: RequestInit) =>
      (url === offersPath ? { items: [] } : await request(url, options)) as T,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
  };
  return render(<MemoryRouter initialEntries={[path]}><AuthContext.Provider value={auth}>
    {access === "page" ? <MyWaitlistsPage /> : <App />}
  </AuthContext.Provider></MemoryRouter>);
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads own active entries with exact times, statuses, positions and string IDs", async () => {
  const request = vi.fn().mockResolvedValue({ items: [entry, { ...entry, id: "22", status: "OFFERED", position: 1 }] });
  mount(request, "/my-waitlists");
  expect(screen.getByText("Loading waitlists...")).toBeTruthy();
  const list = await screen.findByRole("list", { name: "Your waitlists" });
  expect(within(list).getByText("Waiting · Position 2")).toBeTruthy();
  expect(within(list).getByText("Offered · Position 1")).toBeTruthy();
  expect(list.querySelector("time")?.getAttribute("datetime")).toBe(entry.desiredStart);
  expect(request).toHaveBeenCalledWith("/v1/waitlists", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("joins once while pending, uses the selected interval and refreshes positions", async () => {
  let resolve!: (value: WaitlistEntry) => void;
  const request = vi.fn().mockResolvedValueOnce({ items: [] })
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }))
    .mockResolvedValueOnce({ items: [{ ...entry, position: 1 }] });
  mount(request);
  await screen.findByText("No active waitlist entries.");
  const form = screen.getByRole("form", { name: "Join waitlist for Study Room" });
  fireEvent.submit(form);
  fireEvent.submit(form);
  expect(request).toHaveBeenCalledTimes(2);
  expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({
    resourceId: 3, desiredStart: entry.desiredStart, desiredEnd: entry.desiredEnd,
  });
  expect(request.mock.calls[1][1].method).toBe("POST");
  await act(async () => resolve(entry));
  await screen.findByText("Waiting · Position 1");
  expect(screen.getByText("You joined the waitlist. This is not a reservation.")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Already joined" }) as HTMLButtonElement).disabled).toBe(true);
  expect(request).toHaveBeenCalledTimes(3);
});

it("leaves once, removes the cancelled entry, and refreshes remaining positions", async () => {
  let resolve!: (value: WaitlistEntry) => void;
  const request = vi.fn().mockResolvedValueOnce({ items: [entry, { ...entry, id: "22", position: 3 }] })
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }))
    .mockResolvedValueOnce({ items: [{ ...entry, id: "22", position: 2 }] });
  mount(request);
  const leave = await screen.findByRole("button", { name: `Leave waitlist for resource 3, entry ${entry.id}` });
  fireEvent.click(leave);
  fireEvent.click(leave);
  expect(request).toHaveBeenCalledTimes(2);
  expect(request.mock.calls[1]).toEqual([`/v1/waitlists/${entry.id}`, { method: "DELETE" }]);
  await act(async () => resolve({ ...entry, status: "CANCELLED", position: null }));
  await screen.findByText("You left the waitlist.");
  await screen.findByText("Waiting · Position 2");
  expect(screen.queryByRole("button", { name: `Leave waitlist for resource 3, entry ${entry.id}` })).toBeNull();
});

it("preserves an entry after leave fails and allows an explicit retry", async () => {
  const request = vi.fn().mockResolvedValueOnce({ items: [entry] })
    .mockRejectedValueOnce(new ApiError(503, "WAITLIST_STORAGE_UNAVAILABLE", "Unavailable"));
  mount(request);
  const leave = await screen.findByRole("button", { name: /Leave waitlist for/ });
  fireEvent.click(leave);
  expect((await screen.findByRole("alert")).textContent).toContain("temporarily unavailable");
  expect(screen.getByText("Waiting · Position 2")).toBeTruthy();
  await waitFor(() => expect((leave as HTMLButtonElement).disabled).toBe(false));
  expect(request).toHaveBeenCalledTimes(2);
});

it("retries failed list loads and marks retained positions stale on failed refresh", async () => {
  const request = vi.fn().mockRejectedValueOnce(new Error("Unable to connect"))
    .mockResolvedValueOnce({ items: [entry] })
    .mockRejectedValueOnce(new Error("Unable to connect"));
  mount(request);
  await screen.findByText(/Could not load your waitlists/);
  expect(screen.queryByText("No active waitlist entries.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry loading waitlists" }));
  await screen.findByText("Waiting · Position 2");
  fireEvent.click(screen.getByRole("button", { name: /^Refresh (positions|waitlists)$/ }));
  await screen.findByText(/Entries and positions below may be out of date/);
  expect(screen.getByText("Waiting · Position 2")).toBeTruthy();
});

it("refreshes an existing duplicate", async () => {
  const request = vi.fn().mockResolvedValueOnce({ items: [] })
    .mockRejectedValueOnce(new ApiError(409, "WAITLIST_ENTRY_EXISTS", "You already have an active entry for this interval."))
    .mockResolvedValueOnce({ items: [entry] });
  mount(request);
  await screen.findByText("No active waitlist entries.");
  fireEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
  await screen.findByText("You already have an active entry for this interval.");
  await screen.findByRole("button", { name: "Already joined" });
});

it("offers booking when the service rejects an available interval", async () => {
  const request = vi.fn().mockResolvedValueOnce({ items: [] })
    .mockRejectedValueOnce(new ApiError(409, "RESOURCE_ALREADY_AVAILABLE", "This time is available."))
    .mockResolvedValueOnce({ items: [] });
  mount(request);
  await screen.findByText("No active waitlist entries.");
  fireEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
  expect((await screen.findByRole("link", { name: "Book the available time" })).getAttribute("href")).toContain("/reserve?resourceId=3");
});

it("validates empty, reversed, and past times without submitting", async () => {
  const request = vi.fn().mockResolvedValue({ items: [] });
  mount(request, waitlistLink("3", "Study Room"));
  await screen.findByText("No active waitlist entries.");
  fireEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Start date and time"));
  expect(screen.getByRole("alert").textContent).toContain("valid start");
  const future = new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  fireEvent.change(screen.getByLabelText("Start date and time"), { target: { value: future } });
  fireEvent.change(screen.getByLabelText("End date and time"), { target: { value: future } });
  fireEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
  expect(document.activeElement).toBe(screen.getByLabelText("End date and time"));
  fireEvent.change(screen.getByLabelText("Start date and time"), { target: { value: "2020-01-01T10:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
  expect(screen.getByRole("alert").textContent).toContain("future");
  expect(request).toHaveBeenCalledTimes(1);
});

it("keeps entered times and service policy errors without applying fixed frontend limits", async () => {
  const request = vi.fn().mockResolvedValueOnce({ items: [] })
    .mockRejectedValueOnce(new ApiError(422, "DURATION_OUT_OF_RANGE", "Bookings run 15 to 90 minutes."));
  mount(request);
  await screen.findByText("No active waitlist entries.");
  const original = (screen.getByLabelText("Start date and time") as HTMLInputElement).value;
  fireEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
  await screen.findByText("Bookings run 15 to 90 minutes.");
  expect((screen.getByLabelText("Start date and time") as HTMLInputElement).value).toBe(original);
});

it.each(["0", "bad", "9007199254740993"])("rejects unusable resource selection %s", async id => {
  const request = vi.fn().mockResolvedValue({ items: [] });
  mount(request, waitlistLink(id));
  await screen.findByText("No active waitlist entries.");
  expect(screen.queryByRole("button", { name: "Join waitlist" })).toBeNull();
  expect(screen.getByText("Choose a valid resource from the catalog to join a waitlist.")).toBeTruthy();
});

it.each(["administrator", "anonymous"] as const)("guards the direct URL for %s", access => {
  const request = vi.fn();
  mount(request, "/my-waitlists", access);
  expect(screen.getByRole("heading", { name: access === "anonymous" ? "Sign in" : "No access" })).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
  expect(screen.queryByRole("link", { name: "My Waitlists" })).toBeNull();
});

it("shows the student navigation and empty page", async () => {
  mount(vi.fn().mockResolvedValue({ items: [] }), "/my-waitlists", "student");
  await screen.findByText("No active waitlist entries.");
  expect(screen.getByRole("link", { name: "My Waitlists" }).getAttribute("aria-current")).toBe("page");
});

it.each([503, 401, 403, 0])("handles an authenticated waitlist response %s", async status => {
  const waitlistsFetch = vi.fn();
  if (status === 0) waitlistsFetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  else waitlistsFetch.mockResolvedValueOnce(json({ detail: { code: status === 503 ? "BACKEND_UNAVAILABLE" : "REQUEST_REJECTED", message: "Try again" } }, status));
  waitlistsFetch.mockResolvedValue(json({ items: [] }));
  vi.stubGlobal("fetch", async (url: string, options?: RequestInit) => {
    if (url === `${apiBaseUrl}/v1/auth/login`) return json({ accessToken: "test-token", expiresIn: 1800, tokenType: "bearer" });
    if (url === `${apiBaseUrl}/v1/users/me`) return json(profile);
    if (url === `${apiBaseUrl}/v1/waitlists`) return waitlistsFetch(url, options);
    return json({ items: [] });
  });
  render(<MemoryRouter initialEntries={["/my-waitlists"]}><AuthProvider><App /></AuthProvider></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: profile.email } });
  fireEvent.change(screen.getByLabelText("Password", { exact: true }), { target: { value: "test password phrase" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await waitFor(() => expect(waitlistsFetch).toHaveBeenCalledTimes(1));
  expect(new Headers(waitlistsFetch.mock.calls[0][1].headers).get("Authorization")).toBe("Bearer test-token");
  if (status !== 401) {
    await screen.findByText(status === 403 ? /Try again/ : /temporarily unavailable/);
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retry loading waitlists" }));
    await screen.findByText("No active waitlist entries.");
    expect(waitlistsFetch).toHaveBeenCalledTimes(2);
  } else {
    await screen.findByRole("heading", { name: "Sign in" });
    expect(screen.queryByRole("heading", { name: "My Waitlists" })).toBeNull();
  }
});

it("opens the join form from an active resource while preserving filter times", async () => {
  const request = vi.fn().mockResolvedValueOnce({
    id: "3", name: "Study Room", kind: "ROOM", category: "group-study", location: "Library",
    capacity: 4, equipmentType: null, features: [], status: "ACTIVE",
  }).mockResolvedValue({ items: [] });
  mount(request, `/resources/3?${new URLSearchParams({ startTime: entry.desiredStart, endTime: entry.desiredEnd })}`, "student");
  fireEvent.click(await screen.findByRole("link", { name: "Join waitlist" }));
  await screen.findByRole("form", { name: "Join waitlist for Study Room" });
  expect((screen.getByLabelText("Start date and time") as HTMLInputElement).value).not.toBe("");
  expect(request).toHaveBeenLastCalledWith("/v1/waitlists", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it.each(["MAINTENANCE", "DISABLED", "RETIRED"])("does not offer joining for a %s resource", async status => {
  mount(vi.fn().mockResolvedValue({
    id: "3", name: "Study Room", kind: "ROOM", category: "group-study", location: "Library",
    capacity: 4, equipmentType: null, features: [], status,
  }), "/resources/3", "student");
  await screen.findByRole("heading", { name: "Study Room" });
  expect(screen.queryByRole("link", { name: "Join waitlist" })).toBeNull();
});

it("offers the requested interval after a booking conflict", async () => {
  setAccessToken("test-token");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: {
    code: "RESERVATION_CONFLICT", message: "This time is taken.", fieldErrors: [],
    details: { conflictingStart: entry.desiredStart, conflictingEnd: entry.desiredEnd },
  } }, 409)));
  mount(vi.fn().mockResolvedValue({ minimumDurationMinutes: 15, maximumDurationMinutes: 120, advanceDays: 7 }), "/reserve?resourceId=3&name=Study+Room", "student");
  await screen.findByRole("form", { name: "Reserve Study Room" });
  const localStart = new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60_000).toISOString();
  fireEvent.change(screen.getByLabelText("Reservation date"), { target: { value: localStart.slice(0, 10) } });
  fireEvent.change(screen.getByLabelText("Start time"), { target: { value: "10:00" } });
  fireEvent.change(screen.getByLabelText("End time"), { target: { value: "11:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Reserve" }));
  const link = await screen.findByRole("link", { name: "Join waitlist for this time" });
  const target = new URL(link.getAttribute("href")!, "http://localhost");
  expect(target.searchParams.get("desiredStart")).toBe(entry.desiredStart);
  expect(target.searchParams.get("desiredEnd")).toBe(entry.desiredEnd);
  fireEvent.click(link);
  await screen.findByRole("form", { name: "Join waitlist for Study Room" });
  setAccessToken(null);
});

it("discards a late private response after switching accounts", async () => {
  let resolve!: (value: { items: WaitlistEntry[] }) => void;
  const request = vi.fn().mockImplementationOnce(() => new Promise(done => { resolve = done; }))
    .mockResolvedValue({ items: [] });
  const auth: AuthState = {
    user: profile, status: "authenticated", message: "", signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
    request: async <T,>(path: string, options?: RequestInit) =>
      (path === offersPath ? { items: [] } : await request(path, options)) as T,
  };
  const view = render(<MemoryRouter><AuthContext.Provider value={auth}><MyWaitlistsPage /></AuthContext.Provider></MemoryRouter>);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  view.rerender(<MemoryRouter><AuthContext.Provider value={{ ...auth, user: { ...profile, id: "8" } }}><MyWaitlistsPage /></AuthContext.Provider></MemoryRouter>);
  await screen.findByText("No active waitlist entries.");
  await act(async () => resolve({ items: [entry] }));
  expect(screen.queryByText("Waiting · Position 2")).toBeNull();
});
