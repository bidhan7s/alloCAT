import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { ApiRequest } from "../../api";
import App from "../../App";
import { AuthContext, type AuthState } from "../auth/context";
import type { PersonalReservation } from "./api";
import { MyReservationsPage } from "./MyReservationsPage";

const reservation: PersonalReservation = {
  id: "17", resourceId: "3",
  resource: { id: "3", name: "Study room", kind: "ROOM", location: "Library" },
  startTime: new Date(Date.now() + 60_000).toISOString(),
  endTime: new Date(Date.now() + 3_600_000).toISOString(), status: "CONFIRMED",
};

function mount(
  request: (path: string, options?: RequestInit) => Promise<unknown>,
  access: "page" | "student" | "administrator" | "anonymous" = "page",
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
  return render(<MemoryRouter initialEntries={["/my-reservations"]}><AuthContext.Provider value={auth}>
    {access === "page" ? <MyReservationsPage /> : <App />}
  </AuthContext.Provider></MemoryRouter>);
}

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

it("opens the page and navigation link for a student", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce({ items: [] });
  mount(request, "student");
  await screen.findByText("No reservations yet.");
  expect(screen.getByRole("link", { name: "My Reservations" }).getAttribute("aria-current")).toBe("page");
  expect(request).toHaveBeenCalledWith("/v1/reservations", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("rejects an administrator's direct URL without requesting reservations", () => {
  const request = vi.fn<ApiRequest>();
  mount(request, "administrator");
  expect(screen.getByRole("heading", { name: "No access" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "My Reservations" })).toBeNull();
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

it("cancels once, disables duplicate clicks, and updates only the cancelled card", async () => {
  let resolve!: (value: { id: string; status: string; cancelledAt: string; releasedAt: string }) => void;
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce({ items: [reservation, { ...reservation, id: "18", status: "ACTIVE" }] })
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  mount(request);
  const button = await screen.findByRole("button", { name: "Cancel reservation for Study room" });
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect(request).toHaveBeenLastCalledWith("/v1/reservations/17/cancel", { method: "POST" });
  await act(async () => resolve({ id: "17", status: "CANCELLED", cancelledAt: new Date().toISOString(), releasedAt: new Date().toISOString() }));
  await screen.findByText("Cancelled");
  expect(screen.getByText("Checked in")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Cancel reservation/ })).toBeNull();
});

it("keeps the confirmed reservation and offers another attempt after cancellation fails", async () => {
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce({ items: [reservation] })
    .mockRejectedValueOnce(new Error("Please try again."));
  mount(request);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel reservation for Study room" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Cancellation failed");
  expect(screen.getByText("Confirmed")).toBeTruthy();
  await waitFor(() => expect((screen.getByRole("button", { name: /Cancel reservation for/ }) as HTMLButtonElement).disabled).toBe(false));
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
