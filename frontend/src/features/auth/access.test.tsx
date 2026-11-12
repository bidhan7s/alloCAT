import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../../App";
import { AuthProvider } from "./AuthProvider";
import { AuthContext, type AuthState } from "./context";
import { RequireAccess } from "./RequireAccess";
import { AccountNavigation } from "./AccountNavigation";
import { getReturnTo } from "./returnTo";

const profile = { id: "1", name: "Alex", email: "alex@example.com", role: "student" as const };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const token = () => json({ accessToken: "test-token", tokenType: "bearer", expiresIn: 1800 });
const rules = () => json({ minimumDurationMinutes: 15, maximumDurationMinutes: 120, advanceDays: 7 });
const catalog = () => json({
  items: [],
  filters: { category: null, minCapacity: null, features: [], startTime: null, endTime: null, availableOnly: null },
  pagination: { page: 1, pageSize: 20, totalItems: 0, totalPages: 0 },
});
function LocationProbe() {
  const location = useLocation();
  return <output aria-label="Current location">{location.pathname + location.search + location.hash}</output>;
}
function mount(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /><LocationProbe /></AuthProvider></MemoryRouter>);
}
function submitLogin() {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: profile.email } });
  fireEvent.change(screen.getByLabelText("Password", { exact: true }), { target: { value: "secret password phrase" } });
  fireEvent.submit(screen.getByRole("button", { name: "Sign in" }).closest("form")!);
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); sessionStorage.clear(); });

it.each(["/resources", "/admin/resources", "/reserve?resourceId=4&name=Study%20room"])("redirects anonymous direct entry at %s without fetching private data", path => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  mount(path);
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(fetchMock).not.toHaveBeenCalled();
});

it.each(["student", "administrator"])("checks the /me role for a direct admin URL: %s", async role => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => catalog()).mockResolvedValueOnce(token()).mockResolvedValueOnce(json({ ...profile, role })));
  // Browser storage is neither a session nor a role source.
  localStorage.setItem("role", "administrator");
  sessionStorage.setItem("user", JSON.stringify({ ...profile, role: "administrator" }));
  mount("/admin/resources");
  submitLogin();
  await screen.findByRole("heading", { name: role === "administrator" ? "Manage resources" : "No access" });
  expect(!!screen.queryByRole("link", { name: "Manage resources" })).toBe(role === "administrator");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
  if (role === "administrator") expect(screen.getByRole("link", { name: "Manage resources" }).getAttribute("aria-current")).toBe("page");
  else {
    fireEvent.click(screen.getByRole("link", { name: "Back to catalog" }));
    await screen.findByRole("heading", { name: "Catalog" });
  }
});

it("waits for /me and returns to the full deep link after login", async () => {
  let resolve!: (value: Response) => void;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => catalog()).mockResolvedValueOnce(token()).mockImplementationOnce(() => new Promise<Response>(done => { resolve = done; })));
  mount("/resources?category=study#results");
  submitLogin();
  await screen.findByText("Loading your account…");
  expect(screen.queryByRole("heading", { name: "Catalog" })).toBeNull();
  expect(screen.queryByRole("navigation")).toBeNull();
  await act(async () => resolve(json(profile)));
  await screen.findByRole("heading", { name: "Catalog" });
  expect(screen.getByLabelText("Current location").textContent).toBe("/resources?category=study#results");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByRole("heading", { name: "Sign in" });
  expect(screen.queryByRole("navigation")).toBeNull();
});

it("preserves the destination across registration and sign-in", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => catalog()).mockResolvedValueOnce(json(profile, 201)).mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile)));
  mount("/resources?category=music#results");
  fireEvent.click(screen.getByRole("link", { name: "Create an account" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: profile.name } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: profile.email } });
  for (const label of ["Password", "Confirm password"]) fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value: "secret password phrase" } });
  fireEvent.submit(screen.getByRole("button", { name: "Create account" }).closest("form")!);
  await screen.findByText("Account created. Please sign in.");
  submitLogin();
  await screen.findByRole("heading", { name: "Catalog" });
  expect(screen.getByLabelText("Current location").textContent).toBe("/resources?category=music#results");
});

it.each(["anonymous", "signingIn", "loadingUser"] as const)("does not mount protected children or navigation during %s", status => {
  const child = vi.fn(() => <p>Private content</p>);
  const auth: AuthState = { user: profile, status, message: "", signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(), request: vi.fn() };
  const Child = child;
  render(<MemoryRouter initialEntries={["/private"]}><AuthContext.Provider value={auth}>
    <AccountNavigation items={[{ to: "/private", label: "Private" }]} />
    <Routes><Route element={<RequireAccess />}><Route path="/private" element={<Child />} /></Route><Route path="/login" element={<p>Login destination</p>} /></Routes>
  </AuthContext.Provider></MemoryRouter>);
  expect(child).not.toHaveBeenCalled();
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.getByText("Login destination")).toBeTruthy();
});

it("shows a recoverable not-found page", () => {
  mount("/missing");
  expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Back to catalog" })).toBeTruthy();
});

it.each([undefined, null, {}, { returnTo: 1 }, ...["https://example.com", "//example.com", "/\\example.com", "/login", "/register?next=x", "/forbidden", "/a/../login", "/resources\n"].map(returnTo => ({ returnTo }))])("rejects unsafe or looping return destinations: %j", state => {
  expect(getReturnTo(state)).toBe("/resources");
});
it("keeps valid local path, query and fragment", () => {
  expect(getReturnTo({ returnTo: "/reserve?resourceId=4&name=Study%20room#time" })).toBe("/reserve?resourceId=4&name=Study%20room#time");
});

function submitReservation() {
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const date = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`;
  fireEvent.change(screen.getByLabelText("Reservation date"), { target: { value: date } });
  fireEvent.change(screen.getByLabelText("Start time"), { target: { value: "10:00" } });
  fireEvent.change(screen.getByLabelText("End time"), { target: { value: "11:00" } });
  fireEvent.submit(screen.getByRole("form", { name: "Reserve Study room" }));
}

it.each(["student", "administrator"])("restores the reservation deep link for %s and removes the form on sign-out", async role => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json({ ...profile, role })).mockResolvedValueOnce(rules()));
  mount("/reserve?resourceId=4&name=Study%20room");
  submitLogin();
  await screen.findByRole("form", { name: "Reserve Study room" });
  expect(screen.getByLabelText("Current location").textContent).toBe("/reserve?resourceId=4&name=Study%20room");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByRole("heading", { name: "Sign in" });
  expect(screen.queryByRole("form", { name: "Reserve Study room" })).toBeNull();
});

it.each([401, 403])("handles a reservation API %i consistently with the route session", async status => {
  const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
    .mockResolvedValueOnce(rules())
    .mockResolvedValueOnce(json({ detail: { code: status === 401 ? "INVALID_TOKEN" : "FORBIDDEN", message: "Request rejected.", fieldErrors: [] } }, status));
  vi.stubGlobal("fetch", fetchMock);
  mount("/reserve?resourceId=4&name=Study%20room");
  submitLogin();
  await screen.findByRole("form", { name: "Reserve Study room" });
  submitReservation();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
  expect(new Headers(fetchMock.mock.calls[3][1].headers).get("Authorization")).toBe("Bearer test-token");
  if (status === 401) {
    await screen.findByRole("heading", { name: "Sign in" });
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("form", { name: "Reserve Study room" })).toBeNull();
  } else {
    await screen.findByText("Request rejected.");
    expect(screen.getByRole("form", { name: "Reserve Study room" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
  }
});

it("does not let an old reservation 401 sign out a new session", async () => {
  let resolve!: (value: Response) => void;
  const fetchMock = vi.fn().mockImplementation(async () => catalog())
    .mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
    .mockResolvedValueOnce(rules())
    .mockImplementationOnce(() => new Promise<Response>(done => { resolve = done; }))
    .mockResolvedValueOnce(json({ accessToken: "new-token", tokenType: "bearer", expiresIn: 1800 }))
    .mockResolvedValueOnce(json(profile)).mockResolvedValueOnce(rules());
  vi.stubGlobal("fetch", fetchMock);
  mount("/reserve?resourceId=4&name=Study%20room");
  submitLogin();
  await screen.findByRole("form", { name: "Reserve Study room" });
  submitReservation();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByRole("heading", { name: "Sign in" });
  submitLogin();
  await screen.findByRole("form", { name: "Reserve Study room" });
  await act(async () => resolve(json({ detail: { code: "INVALID_TOKEN", message: "Old session expired.", fieldErrors: [] } }, 401)));
  expect(screen.getByRole("form", { name: "Reserve Study room" })).toBeTruthy();
  expect((screen.getByLabelText("Reservation date") as HTMLInputElement).value).toBe("");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
});
