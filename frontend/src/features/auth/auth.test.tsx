import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../../App";
import { AuthProvider } from "./AuthProvider";
import { useAuth } from "./context";
import { request } from "./api";
import { validate } from "./validation";
import { getAccessToken } from "../../lib/session";

const profile = { id: "9007199254740993", name: "Alex", email: "alex@example.com", role: "student" };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const token = () => json({ accessToken: "test-token", tokenType: "bearer", expiresIn: 1800 });
const catalog = () => json({
  items: [],
  filters: { category: null, minCapacity: null, features: [], startTime: null, endTime: null, availableOnly: null },
  pagination: { page: 1, pageSize: 20, totalItems: 0, totalPages: 0 },
});
function mount(path = "/login", extra?: React.ReactNode) {
  return render(<MemoryRouter initialEntries={[path]}><AuthProvider><App />{extra}</AuthProvider></MemoryRouter>);
}
async function fillLogin() {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Email"), "alex@example.com");
  await user.type(screen.getByLabelText("Password", { exact: true }), "secret password phrase");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  return user;
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

it("validates Unicode boundaries and preserves password spaces", () => {
  const values = { name: "Alex", email: "alex@example.com", password: "😀".repeat(15), confirmPassword: "😀".repeat(15) };
  expect(validate(values, true)).toEqual({});
  expect(validate({ ...values, password: "😀".repeat(14) }, true).password).toContain("15");
  expect(validate({ ...values, password: "😀".repeat(129) }, true).password).toContain("128");
  expect(validate({ ...values, password: "x" }, false)).toEqual({});
  expect(validate({ ...values, password: " a long password ", confirmPassword: "a long password" }, true).confirmPassword).toContain("match");
});

it("blocks invalid registration, focuses the first field, and sends only the contract", async () => {
  const fetchMock = vi.fn().mockResolvedValue(json(profile, 201));
  vi.stubGlobal("fetch", fetchMock);
  mount("/register");
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Name"));
  expect(fetchMock).not.toHaveBeenCalled();
  await user.type(screen.getByLabelText("Name"), " Alex ");
  await user.type(screen.getByLabelText("Email"), "ALEX@example.com");
  const password = " a long password phrase ";
  await user.type(screen.getByLabelText("Password", { exact: true }), password);
  await user.type(screen.getByLabelText("Confirm password", { exact: true }), password);
  await user.click(screen.getByRole("button", { name: "Show password" }));
  expect(screen.getByLabelText("Password", { exact: true }).getAttribute("type")).toBe("text");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  await screen.findByText("Account created. Please sign in.");
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ name: "Alex", email: "alex@example.com", password });
  expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe(profile.email);
  expect((screen.getByLabelText("Password", { exact: true }) as HTMLInputElement).value).toBe("");
});

it("shows duplicate email backend feedback", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: { code: "EMAIL_ALREADY_REGISTERED", message: "Email already registered.", fieldErrors: [{ field: "email", message: "Choose another email." }] } }, 409)));
  mount("/register");
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Alex" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: profile.email } });
  for (const label of ["Password", "Confirm password"]) fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value: "long password phrase" } });
  fireEvent.submit(screen.getByRole("button", { name: "Create account" }).closest("form")!);
  await screen.findByText("Choose another email.");
  expect(document.activeElement).toBe(screen.getByLabelText("Email"));
});

it("clears rejected passwords and prevents duplicate login while pending", async () => {
  let resolve!: (value: Response) => void;
  const fetchMock = vi.fn(() => new Promise<Response>(done => { resolve = done; }));
  vi.stubGlobal("fetch", fetchMock);
  mount();
  await fillLogin();
  fireEvent.submit(screen.getByRole("button", { name: "Signing in…" }).closest("form")!);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await act(async () => resolve(json({ detail: { code: "INVALID_CREDENTIALS", message: "Email or password is incorrect.", fieldErrors: [] } }, 401)));
  await screen.findByText("Email or password is incorrect.");
  expect((screen.getByLabelText("Password", { exact: true }) as HTMLInputElement).value).toBe("");
  expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe(profile.email);
});

it("waits for /me, retries a network failure, and signs out without browser storage", async () => {
  const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(json(profile)).mockResolvedValueOnce(catalog());
  vi.stubGlobal("fetch", fetchMock);
  mount();
  const user = await fillLogin();
  await screen.findByRole("button", { name: "Retry account lookup" });
  expect(screen.queryByRole("heading", { name: "Catalog" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Retry account lookup" }));
  await screen.findByText("0 resources");
  expect(new Headers(fetchMock.mock.calls[1][1].headers).get("Authorization")).toBe("Bearer test-token");
  expect(new Headers(fetchMock.mock.calls[3][1].headers).get("Authorization")).toBe("Bearer test-token");
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
  await user.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByLabelText("Email");
  expect(screen.queryByRole("heading", { name: "Catalog" })).toBeNull();
});

it("ignores a late /me response after ending the session", async () => {
  let resolve!: (value: Response) => void;
  const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockImplementationOnce(() => new Promise<Response>(done => { resolve = done; }));
  vi.stubGlobal("fetch", fetchMock);
  mount();
  const user = await fillLogin();
  await screen.findByText("Loading your account…");
  await user.click(screen.getByRole("button", { name: "Back to sign in" }));
  await act(async () => resolve(json(profile)));
  expect(screen.queryByRole("heading", { name: "Catalog" })).toBeNull();
  expect(screen.getByLabelText("Email")).toBeTruthy();
});

function ProtectedProbe() {
  const auth = useAuth();
  return <><button onClick={() => { void auth.request("/v1/example").catch(() => undefined); }}>Protected call</button>
    <button onClick={auth.signOut}>End session</button></>;
}
it.each([401, 403, 500])("handles protected %i according to the session contract", async status => {
  const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
    .mockResolvedValueOnce(catalog())
    .mockResolvedValueOnce(json({ detail: { code: "FAILURE", message: "Request rejected.", fieldErrors: [] } }, status));
  vi.stubGlobal("fetch", fetchMock);
  mount("/login", <ProtectedProbe />);
  const user = await fillLogin();
  await screen.findByText("0 resources");
  await user.click(screen.getByRole("button", { name: "Protected call" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
  if (status === 401) await screen.findByLabelText("Email");
  else expect(screen.getByRole("heading", { name: "Catalog" })).toBeTruthy();
});

it("does not restore an authenticated session on a new mount", () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  mount("/resources");
  expect(screen.getByLabelText("Email")).toBeTruthy();
  expect(fetchMock).not.toHaveBeenCalled();
});

it("rejects external protected request targets", async () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  await expect(request("https://example.com/steal")).rejects.toThrow("API-relative");
  expect(fetchMock).not.toHaveBeenCalled();
});

it("clears the session when its token expires", async () => {
  const fetchMock = vi.fn().mockResolvedValueOnce(token()).mockResolvedValueOnce(json(profile))
    .mockResolvedValueOnce(catalog());
  vi.stubGlobal("fetch", fetchMock);
  mount("/login", <ProtectedProbe />);
  await fillLogin();
  await screen.findByText("0 resources");
  vi.useFakeTimers();
  vi.setSystemTime(Date.now() + 1800 * 1000 + 1);
  await act(async () => { window.dispatchEvent(new Event("focus")); });
  expect(screen.getByText("Your session has expired. Please sign in again.")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Catalog" })).toBeNull();
  expect(getAccessToken()).toBeNull();
  expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  const sentBeforeRetry = fetchMock.mock.calls.length;
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Protected call" })); });
  expect(fetchMock).toHaveBeenCalledTimes(sentBeforeRetry);
});
