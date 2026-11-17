import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import jsQR from "jsqr";

vi.mock("jsqr", () => ({ default: vi.fn() }));

import App from "../../App";
import { AuthContext, type AuthState } from "../auth/context";
import { ApiError } from "../auth/api";
import { CheckInPage } from "./CheckInPage";
import type { PersonalReservation, ReservationCheckedIn } from "./api";
import { formatTimeRange } from "./format";

function authFor(request: (path: string, options?: RequestInit) => Promise<unknown>, role: "student" | "administrator" = "student"): AuthState {
  return {
    user: { id: "1", name: "Alex", email: "alex@example.com", role },
    status: "authenticated", message: "",
    request: async <T,>(path: string, options?: RequestInit) => await request(path, options) as T,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
  };
}

function page(auth: AuthState, app = false, url = "/check-in") {
  return <MemoryRouter initialEntries={[url]}>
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

beforeEach(() => { vi.spyOn(document, "hasFocus").mockReturnValue(true); });

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const selectedRoom: PersonalReservation = {
  id: "9007199254740993", resourceId: "123",
  resource: { id: "123", name: "Library room", kind: "ROOM", location: "Library" },
  startTime: "2026-10-26T15:00:00Z", endTime: "2026-10-26T16:00:00Z",
  checkinDeadline: "2026-10-26T15:23:00Z", status: "CONFIRMED",
};
const secondRoom: PersonalReservation = {
  ...selectedRoom, id: "9223372036854775807", resourceId: "456",
  resource: { id: "456", name: "Science room", kind: "ROOM", location: "Science building" },
};

it.each([selectedRoom, secondRoom])("selects and submits the exact large ID $id from two bookings", async (booking) => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-10-26T15:20:00Z"));
  const request = vi.fn().mockResolvedValueOnce({ items: [selectedRoom, secondRoom] })
    .mockResolvedValueOnce({ ...result, id: booking.id });
  render(page(authFor(request), false, `/check-in?reservationId=${booking.id}`));
  expect(screen.getByRole("status").textContent).toContain("Loading your reservation");
  await screen.findByRole("heading", { name: booking.resource!.name });
  expect(screen.queryByLabelText("Reservation ID")).toBeNull();
  expect(screen.getByText(booking.resource!.location)).toBeTruthy();
  expect(screen.getByText(formatTimeRange(booking.startTime, booking.endTime), { normalizer: (text) => text })).toBeTruthy();
  expect(document.querySelector("time")?.getAttribute("datetime")).toBe(booking.checkinDeadline);
  fireEvent.change(screen.getByLabelText("Simulated room QR"), { target: { value: `room:${booking.resourceId}` } });
  submit();
  await screen.findByText(`Check-in recorded for reservation ${booking.id}.`);
  expect(request).toHaveBeenNthCalledWith(1, "/v1/reservations", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(request).toHaveBeenNthCalledWith(2, `/v1/reservations/${booking.id}/check-in`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ qrPayload: `room:${booking.resourceId}` }),
  });
});

it.each(["9007199254740992", "09007199254740993", ""])("rejects an unknown or non-exact ID '%s'", async (id) => {
  const request = vi.fn().mockResolvedValueOnce({ items: [selectedRoom, secondRoom] });
  render(page(authFor(request), false, `/check-in?reservationId=${id}`));
  await screen.findByText(/This reservation is unavailable for check-in/);
  expect(screen.getByRole("link", { name: "Back to My Reservations" }).getAttribute("href")).toBe("/my-reservations");
  expect(screen.queryByRole("form")).toBeNull();
  expect(screen.queryByText("Library room")).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it.each([
  { status: "ACTIVE" },
  { resource: { ...selectedRoom.resource!, kind: "EQUIPMENT" as const } },
  { checkinDeadline: null },
  { checkinDeadline: selectedRoom.startTime },
  { startTime: "2026-10-26T15:01:00Z" },
  { resource: null },
])("rejects an ineligible selected booking %j", async (fields) => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse(selectedRoom.startTime));
  const request = vi.fn().mockResolvedValueOnce({ items: [{ ...selectedRoom, ...fields }] });
  render(page(authFor(request), false, `/check-in?reservationId=${selectedRoom.id}`));
  await screen.findByText(/This reservation is unavailable for check-in/);
  expect(screen.queryByRole("form")).toBeNull();
  expect(screen.getByRole("link", { name: "Back to My Reservations" })).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(1);
});

it("rejects a selected booking that reaches its deadline before submission", async () => {
  const clock = vi.spyOn(Date, "now").mockReturnValue(Date.parse(selectedRoom.startTime));
  const request = vi.fn().mockResolvedValueOnce({ items: [selectedRoom] });
  render(page(authFor(request), false, `/check-in?reservationId=${selectedRoom.id}`));
  await screen.findByRole("form");
  fireEvent.change(screen.getByLabelText("Simulated room QR"), { target: { value: "room:123" } });
  clock.mockReturnValue(Date.parse(selectedRoom.checkinDeadline!));
  submit();
  expect(screen.getByText(/This reservation is unavailable for check-in/)).toBeTruthy();
  expect(screen.queryByRole("form")).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it("shows a return link when owner history cannot be loaded", async () => {
  const request = vi.fn().mockRejectedValueOnce(new Error("Offline"));
  render(page(authFor(request), false, `/check-in?reservationId=${selectedRoom.id}`));
  await screen.findByText(/We couldn't load your reservations/);
  expect(screen.getByRole("link", { name: "Back to My Reservations" })).toBeTruthy();
  expect(screen.queryByRole("form")).toBeNull();
});

it("resets selection and QR input when navigating to a different booking", async () => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse(selectedRoom.startTime));
  const request = vi.fn().mockResolvedValue({ items: [selectedRoom, secondRoom] });
  render(<MemoryRouter initialEntries={[`/check-in?reservationId=${selectedRoom.id}`]}>
    <AuthContext.Provider value={authFor(request)}>
      <Link to={`/check-in?reservationId=${secondRoom.id}`}>Choose second booking</Link>
      <CheckInPage />
    </AuthContext.Provider>
  </MemoryRouter>);
  await screen.findByRole("heading", { name: "Library room" });
  fireEvent.change(screen.getByLabelText("Simulated room QR"), { target: { value: "room:123" } });
  fireEvent.click(screen.getByRole("link", { name: "Choose second booking" }));
  await screen.findByRole("heading", { name: "Science room" });
  expect((screen.getByLabelText("Simulated room QR") as HTMLInputElement).value).toBe("");
});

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
  expect(screen.getByRole("button", { name: "Checking in…" }).getAttribute("aria-disabled")).toBe("true");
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
  const time = document.querySelector("time")!;
  expect(time.textContent).toBe(new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "long" }).format(new Date(result.checkedInAt)));
  expect(time.textContent).not.toBe(result.checkedInAt);
  expect(time.getAttribute("datetime")).toBe(result.checkedInAt);
  expect(screen.getByRole("region", { name: "Check-in result" }).textContent).toContain(`Check-in recorded for reservation ${result.id}`);
  expect(screen.getByRole("status").textContent).toBe("");
});

it("announces an API failure and permits manual retry without automatic retries", async () => {
  const request = vi.fn().mockRejectedValueOnce(new ApiError(409, "ROOM_QR_MISMATCH", "This QR code identifies a different room."))
    .mockResolvedValueOnce(result);
  render(page(authFor(request)));
  fill();
  submit();
  expect((await screen.findByRole("region", { name: "Check-in error" })).textContent).toBe("This QR code identifies a different room.");
  expect(request).toHaveBeenCalledTimes(1);
  submit();
  await screen.findByText("Reservation status: ACTIVE");
  expect(screen.queryByRole("region", { name: "Check-in error" })).toBeNull();
  expect(request).toHaveBeenCalledTimes(2);
});

it.each(["0", "01", "9223372036854775808", "1e3", "-1"])("rejects invalid reservation ID %s without a request", id => {
  const request = vi.fn();
  render(page(authFor(request)));
  fill(id);
  submit();
  expect(screen.getByText("Enter a reservation ID from 1 to 9223372036854775807.")).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByLabelText("Reservation ID"));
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
  expect(screen.queryByRole("region", { name: "Check-in error" })).toBeNull();
  expect((screen.getByRole("button", { name: "Check in" }) as HTMLButtonElement).disabled).toBe(false);
});

it("discards a late failure after an input changes", async () => {
  const pending = deferred();
  render(page(authFor(vi.fn().mockReturnValue(pending.promise))));
  fill();
  submit();
  fireEvent.change(screen.getByLabelText("Simulated room QR"), { target: { value: "room:456" } });
  await act(async () => pending.reject(new Error("Old request failed")));
  expect(screen.queryByRole("region", { name: "Check-in error" })).toBeNull();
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
  expect(screen.queryByRole("region", { name: "Check-in error" })).toBeNull();
});

it.each(["resolve", "reject"] as const)("retains pending button focus and focuses the summary on %s without a duplicate live announcement", async outcome => {
  const pending = deferred();
  render(page(authFor(vi.fn().mockReturnValue(pending.promise))));
  fill();
  const button = screen.getByRole("button", { name: "Check in" });
  button.focus();
  submit();
  expect(document.activeElement).toBe(button);
  expect(button.getAttribute("aria-disabled")).toBe("true");
  await act(async () => {
    if (outcome === "resolve") pending.resolve(result);
    else pending.reject(new Error("Network unavailable"));
  });
  const summary = screen.getByRole("region", { name: outcome === "resolve" ? "Check-in result" : "Check-in error" });
  expect(document.activeElement).toBe(summary);
  expect(summary.getAttribute("tabindex")).toBe("-1");
  expect(summary.hasAttribute("aria-live")).toBe(false);
  expect(screen.getByRole("status").textContent).toBe("");
  expect(screen.queryByRole("alert")).toBeNull();
});

it.each(["resolve", "reject"] as const)("does not steal focus after movement away and back on %s", async outcome => {
  const pending = deferred();
  render(page(authFor(vi.fn().mockReturnValue(pending.promise))));
  fill();
  const button = screen.getByRole("button", { name: "Check in" });
  button.focus();
  submit();
  screen.getByLabelText("Simulated room QR").focus();
  button.focus();
  await act(async () => {
    if (outcome === "resolve") pending.resolve(result);
    else pending.reject(new Error("Network unavailable"));
  });
  expect(document.activeElement).toBe(button);
  expect(screen.getByRole("status").textContent).toContain(outcome === "resolve" ? "Check-in recorded" : "Network unavailable");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("does not move focus when the browser loses focus during submission", async () => {
  const pending = deferred();
  render(page(authFor(vi.fn().mockReturnValue(pending.promise))));
  fill();
  const button = screen.getByRole("button", { name: "Check in" });
  button.focus();
  submit();
  fireEvent(window, new Event("blur"));
  await act(async () => pending.resolve(result));
  expect(document.activeElement).toBe(button);
  expect(screen.getByRole("status").textContent).toContain("Check-in recorded");
});

it.each(["Reservation ID", "Simulated room QR"])("focuses invalid %s and associates its error without an alert", label => {
  const request = vi.fn();
  render(page(authFor(request)));
  if (label === "Simulated room QR") fill("42", "");
  submit();
  const input = screen.getByLabelText(label);
  expect(document.activeElement).toBe(input);
  expect(input.getAttribute("aria-invalid")).toBe("true");
  expect(input.getAttribute("aria-describedby")).toContain("check-in-field-error");
  expect(document.getElementById("check-in-field-error")?.textContent).toContain(label === "Reservation ID" ? "Enter a reservation ID" : "Enter the room QR text");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("status").textContent).toBe("");
  expect(request).not.toHaveBeenCalled();
});

it("neither focuses nor announces a stale response after an input edit", async () => {
  const pending = deferred();
  render(page(authFor(vi.fn().mockReturnValue(pending.promise))));
  fill();
  screen.getByRole("button", { name: "Check in" }).focus();
  submit();
  const input = screen.getByLabelText("Reservation ID");
  input.focus();
  fireEvent.change(input, { target: { value: "42" } });
  await act(async () => pending.resolve(result));
  expect(document.activeElement).toBe(input);
  expect(screen.queryByRole("region", { name: "Check-in result" })).toBeNull();
  expect(screen.getByRole("status").textContent).toBe("");
});


it("keeps manual check-in available when the selected form camera is unavailable", async () => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse(selectedRoom.startTime));
  // No mediaDevices API in this environment exercises the real scanner fallback.
  const request = vi.fn().mockResolvedValueOnce({ items: [selectedRoom] }).mockResolvedValue({ ...result, id: selectedRoom.id });
  render(page(authFor(request), false, `/check-in?reservationId=${selectedRoom.id}`));
  await screen.findByRole("form");
  fireEvent.click(screen.getByRole("button", { name: "Start camera" }));
  expect(screen.getByText(/Camera unavailable/)).toBeTruthy();
  const input = screen.getByLabelText("Simulated room QR") as HTMLInputElement;
  expect(input.disabled).toBe(false);
  fireEvent.change(input, { target: { value: "room:123" } });
  expect(request).toHaveBeenCalledTimes(1);
  submit();
  await screen.findByText(`Check-in recorded for reservation ${selectedRoom.id}.`);
  expect(request).toHaveBeenCalledTimes(2);
});


it("stops an active camera on valid manual submission and ignores a late scan while pending", async () => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse(selectedRoom.startTime));
  const stop = vi.fn();
  const getUserMedia = vi.fn().mockResolvedValue({ getTracks: () => [{ stop }] });
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
  let frame!: FrameRequestCallback;
  vi.stubGlobal("requestAnimationFrame", vi.fn((callback: FrameRequestCallback) => { frame = callback; return 1; }));
  const cancelFrame = vi.fn();
  vi.stubGlobal("cancelAnimationFrame", cancelFrame);
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(), getImageData: () => ({ data: new Uint8ClampedArray(16) }),
  } as unknown as CanvasRenderingContext2D);
  const response = deferred();
  const request = vi.fn().mockResolvedValueOnce({ items: [selectedRoom] }).mockReturnValueOnce(response.promise);
  render(page(authFor(request), false, `/check-in?reservationId=${selectedRoom.id}`));
  await screen.findByRole("form");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Start camera" })); });
  const preview = screen.getByLabelText("Camera preview") as HTMLVideoElement;
  Object.defineProperties(preview, { readyState: { value: 2 }, videoWidth: { value: 2 }, videoHeight: { value: 2 } });
  expect(stop).not.toHaveBeenCalled();
  const input = screen.getByLabelText("Simulated room QR") as HTMLInputElement;
  fireEvent.change(input, { target: { value: "room:123" } });
  fireEvent.click(screen.getByRole("button", { name: "Check in" }));
  expect(stop).toHaveBeenCalledOnce();
  expect(cancelFrame).toHaveBeenCalledWith(1);
  expect(screen.queryByRole("button", { name: "Start camera" })).toBeNull();
  expect(request).toHaveBeenLastCalledWith(`/v1/reservations/${selectedRoom.id}/check-in`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qrPayload: "room:123" }),
  });
  // A frame already queued before cancellation must not decode or update the form.
  vi.mocked(jsQR).mockReturnValue({ data: "room:456" } as ReturnType<typeof jsQR>);
  act(() => frame(0));
  expect(jsQR).not.toHaveBeenCalled();
  expect(input.value).toBe("room:123");
  submit();
  expect(request).toHaveBeenCalledTimes(2);
  await act(async () => response.resolve({ ...result, id: selectedRoom.id }));
  expect(screen.getByText(`Check-in recorded for reservation ${selectedRoom.id}.`)).toBeTruthy();
});
