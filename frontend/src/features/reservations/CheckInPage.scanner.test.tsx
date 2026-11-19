import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthContext, type AuthState } from "../auth/context";
import { CheckInPage } from "./CheckInPage";
import type { PersonalReservation } from "./api";

// Exercise the form boundary; camera permission and stream lifecycle have their own tests.
const scanner = vi.hoisted(() => ({ text: "room:123" }));
vi.mock("./CameraScanner", () => ({
  CameraScanner: ({ onScan }: { onScan: (text: string) => void }) =>
    <button type="button" onClick={() => onScan(scanner.text)}>Simulate scan</button>,
}));
const booking: PersonalReservation = {
  id: "9007199254740993", resourceId: "123",
  resource: { id: "123", name: "Library room", kind: "ROOM", location: "Library" },
  startTime: "2026-10-26T15:00:00Z", endTime: "2026-10-26T16:00:00Z",
  checkinDeadline: "2026-10-26T15:23:00Z", status: "CONFIRMED",
};
beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse(booking.startTime));
  scanner.text = "room:123";
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
async function form(selected = booking) {
  const request = vi.fn().mockResolvedValueOnce({ items: [selected] }).mockResolvedValue({
    id: selected.id, checkedInAt: booking.startTime, status: "ACTIVE",
  });
  const auth: AuthState = {
    user: { id: "1", name: "Alex", email: "alex@example.com", role: "student" },
    status: "authenticated", message: "", request,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
  };
  render(<MemoryRouter initialEntries={[`/check-in?reservationId=${selected.id}`]}>
    <AuthContext.Provider value={auth}><CheckInPage /></AuthContext.Provider>
  </MemoryRouter>);
  await screen.findByRole("form");
  return request;
}
function scan(text: string) {
  scanner.text = text;
  fireEvent.click(screen.getByRole("button", { name: "Simulate scan" }));
}
function field() { return screen.getByLabelText("Room QR code") as HTMLInputElement; }

it.each(["123", "9223372036854775807"])("fills a valid scan for room %s without submitting until confirmation", async resourceId => {
  const request = await form({ ...booking, resourceId });
  const text = `room:${resourceId}`;
  scan(text);
  expect(field().value).toBe(text);
  expect(request).toHaveBeenCalledTimes(1); // Only the reservation lookup.
  fireEvent.click(screen.getByRole("button", { name: "Check in" }));
  await screen.findByText(`Check-in recorded for reservation ${booking.id}.`);
  expect(request).toHaveBeenCalledTimes(2);
  expect(request).toHaveBeenLastCalledWith(`/v1/reservations/${booking.id}/check-in`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qrPayload: text }),
  });
});

it.each([
  ["not a room", "not a valid room QR"],
  ["room:0123", "not a valid room QR"],
  ["room:0", "not a valid room QR"],
  ["room:9223372036854775808", "not a valid room QR"],
  ["room:123 ", "not a valid room QR"],
  ["room:123 extra text beyond 24 characters", "not a valid room QR"],
  ["room:456", "different room"],
])("keeps full invalid scan %j visible and allows manual correction", async (text, message) => {
  const request = await form();
  scan(text);
  expect(field().value).toBe(text);
  expect(field().getAttribute("aria-invalid")).toBe("true");
  expect(document.getElementById("check-in-field-error")?.textContent).toContain(message);
  expect(field().disabled).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Check in" }));
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(field(), { target: { value: "room:123" } });
  expect(field().getAttribute("aria-invalid")).toBeNull();
  expect(screen.queryByText(new RegExp(message))).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Check in" }));
  await screen.findByText(`Check-in recorded for reservation ${booking.id}.`);
  expect(request).toHaveBeenCalledTimes(2);
});

it("uses the same validation for typing and scanning", async () => {
  await form();
  fireEvent.change(field(), { target: { value: "room:456" } });
  expect(document.getElementById("check-in-field-error")?.textContent).toContain("different room");
  scan("room:123");
  expect(screen.queryByText(/different room/)).toBeNull();
  expect(field().value).toBe("room:123");
});


it.each([
  ["123", "\n"],
  ["9223372036854775807", "\r\n"],
])("explains a scanned trailing line break for room %s and blocks submission", async (resourceId, lineBreak) => {
  const request = await form({ ...booking, resourceId });
  const text = `room:${resourceId}`;
  const message = "This QR code contains a line break. Rescan it or enter the room code manually.";
  scan(text + lineBreak);
  expect(field().value).toBe(text);
  expect(document.getElementById("check-in-field-error")?.textContent).toBe(message);
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Check in" }));
  expect(document.getElementById("check-in-field-error")?.textContent).toBe(message);
  expect(request).toHaveBeenCalledTimes(1);
  scan(text);
  expect(field().getAttribute("aria-invalid")).toBeNull();
});
