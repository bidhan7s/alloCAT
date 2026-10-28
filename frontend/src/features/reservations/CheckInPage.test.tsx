import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import App from "../../App";
import { AuthContext, type AuthState } from "../auth/context";
import { ApiError } from "../auth/api";
import { CheckInPage } from "./CheckInPage";
import type { ReservationCheckedIn } from "./api";

function authFor(request: (path: string, options?: RequestInit) => Promise<unknown>, role: "student" | "administrator" = "student"): AuthState {
  return {
    user: { id: "1", name: "Alex", email: "alex@example.com", role },
    status: "authenticated", message: "",
    request: async <T,>(path: string, options?: RequestInit) => await request(path, options) as T,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
  };
}

function page(auth: AuthState, app = false) {
  return <MemoryRouter initialEntries={["/check-in"]}>
    <AuthContext.Provider value={auth}>{app ? <App /> : <CheckInPage />}</AuthContext.Provider>
  </MemoryRouter>;
}

function fill(id = "9223372036854775807", qr = "room:123") {
  fireEvent.change(screen.getByLabelText("Reservation ID"), { target: { value: id } });
  fireEvent.change(screen.getByLabelText("Simulated room QR"), { target: { value: qr } });
}

function submit() { fireEvent.submit(screen.getByRole("form", { name: "Room check-in" })); }

function deferred() {
  let resolve!: (value: ReservationCheckedIn) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<ReservationCheckedIn>((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

const result: ReservationCheckedIn = { id: "9223372036854775807", status: "ACTIVE", checkedInAt: "2026-10-26T15:04:00.123456Z" };

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it.each(["student", "administrator"] as const)("opens /check-in and its navigation for %s without fetching history", role => {
  const request = vi.fn();
  render(page(authFor(request, role), true));
  expect(screen.getByRole("form", { name: "Room check-in" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Check in" }).getAttribute("aria-current")).toBe("page");
  expect(request).not.toHaveBeenCalled();
});

it("redirects anonymous entry to login without exposing the form or navigation", () => {
  const request = vi.fn();
  render(page({ ...authFor(request), user: null, status: "anonymous" }, true));
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(screen.queryByRole("form", { name: "Room check-in" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Check in" })).toBeNull();
  expect(request).not.toHaveBeenCalled();
});

it("submits the exact string ID and QR once even for synchronous duplicate submits", async () => {
  const pending = deferred();
  const request = vi.fn().mockReturnValue(pending.promise);
  render(page(authFor(request)));
  fill();
  const form = screen.getByRole("form", { name: "Room check-in" });
  act(() => {
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
  expect(request).toHaveBeenCalledExactlyOnceWith("/v1/reservations/9223372036854775807/check-in", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qrPayload: "room:123" }),
  });
  expect((screen.getByRole("button", { name: "Checking in…" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByRole("status").textContent).toContain("Submitting check-in");
  await act(async () => pending.resolve(result));
  expect((screen.getByRole("button", { name: "Check in" }) as HTMLButtonElement).disabled).toBe(false);
});

it.each(["ACTIVE", "COMPLETED", "EXPIRED"] as const)("shows the original timestamp and server status %s without implying reactivation", async status => {
  const request = vi.fn().mockResolvedValue({ ...result, status });
  render(page(authFor(request)));
  fill();
  submit();
  await screen.findByText(`Reservation status: ${status}`);
  const time = screen.getByText(result.checkedInAt);
  expect(time.getAttribute("datetime")).toBe(result.checkedInAt);
  expect(screen.getByRole("status").textContent).toContain(`Check-in recorded for reservation ${result.id}`);
});

it("announces an API failure and permits manual retry without automatic retries", async () => {
  const request = vi.fn().mockRejectedValueOnce(new ApiError(409, "ROOM_QR_MISMATCH", "This QR code identifies a different room."))
    .mockResolvedValueOnce(result);
  render(page(authFor(request)));
  fill();
  submit();
  expect((await screen.findByRole("alert")).textContent).toBe("This QR code identifies a different room.");
  expect(request).toHaveBeenCalledTimes(1);
  submit();
  await screen.findByText("Reservation status: ACTIVE");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(request).toHaveBeenCalledTimes(2);
});

it.each(["0", "01", "9223372036854775808", "1e3", "-1"])("rejects invalid reservation ID %s without a request", id => {
  const request = vi.fn();
  render(page(authFor(request)));
  fill(id);
  submit();
  expect(screen.getByRole("alert").textContent).toContain("Enter a reservation ID");
  expect(request).not.toHaveBeenCalled();
});

it.each(["Reservation ID", "Simulated room QR"])("discards a late success after %s changes, even if the input is restored", async label => {
  const pending = deferred();
  const request = vi.fn().mockReturnValue(pending.promise);
  render(page(authFor(request)));
  fill();
  submit();
  const input = screen.getByLabelText(label) as HTMLInputElement;
  const original = input.value;
  fireEvent.change(input, { target: { value: label === "Reservation ID" ? "42" : "room:456" } });
  fireEvent.change(input, { target: { value: original } });
  await act(async () => pending.resolve(result));
  expect(screen.getByRole("status").textContent).toBe("");
  expect(screen.queryByRole("alert")).toBeNull();
  expect((screen.getByRole("button", { name: "Check in" }) as HTMLButtonElement).disabled).toBe(false);
});

it("discards a late failure after an input changes", async () => {
  const pending = deferred();
  render(page(authFor(vi.fn().mockReturnValue(pending.promise))));
  fill();
  submit();
  fireEvent.change(screen.getByLabelText("Simulated room QR"), { target: { value: "room:456" } });
  await act(async () => pending.reject(new Error("Old request failed")));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("clears displayed success when an input changes", async () => {
  render(page(authFor(vi.fn().mockResolvedValue(result))));
  fill();
  submit();
  await screen.findByText("Reservation status: ACTIVE");
  fireEvent.change(screen.getByLabelText("Reservation ID"), { target: { value: "42" } });
  expect(screen.getByRole("status").textContent).toBe("");
});

it.each(["resolve", "reject"] as const)("ignores a late %s after logout and a new login", async outcome => {
  const pending = deferred();
  const auth = authFor(vi.fn().mockReturnValue(pending.promise));
  const view = render(page(auth));
  fill();
  submit();
  view.rerender(page({ ...auth, user: null, status: "anonymous" }));
  expect(screen.queryByRole("form")).toBeNull();
  view.rerender(page(auth));
  await act(async () => {
    if (outcome === "resolve") pending.resolve(result);
    else pending.reject(new Error("Old session failed"));
  });
  expect((screen.getByLabelText("Reservation ID") as HTMLInputElement).value).toBe("");
  expect(screen.getByRole("status").textContent).toBe("");
  expect(screen.queryByRole("alert")).toBeNull();
});
