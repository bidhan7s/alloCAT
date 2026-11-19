import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import App from "../../App";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import type { NotificationItem } from "./api";
import type { PersonalReservation } from "../reservations/api";

const notice: NotificationItem = {
  id: "42", eventId: "17", eventType: "BOOKING_CONFIRMED", payload: { reservationId: "17" },
  createdAt: "2026-11-19T15:00:00Z", readAt: null,
};
const notifications = (item = notice) => ({ items: [item], limit: 20, offset: 0, hasMore: false, hasUnread: item.readAt === null });
const booking: PersonalReservation = {
  id: "17", resourceId: "3", status: "CANCELLED", checkinDeadline: null,
  resource: { id: "3", name: "Study room", kind: "ROOM", location: "Library" },
  startTime: "2026-11-20T15:00:00Z", endTime: "2026-11-20T16:00:00Z",
};
function auth(request: ApiRequest, id = "1", role: "student" | "administrator" = "student"): AuthState {
  return { user: { id, name: "User", email: "user@example.com", role }, status: "authenticated", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn() };
}
function view(value: AuthState, path = "/notifications") {
  return <MemoryRouter initialEntries={[path]}><AuthContext.Provider value={value}><App /></AuthContext.Provider></MemoryRouter>;
}
afterEach(cleanup);

it.each(["student", "administrator"] as const)("opens fresh cancelled booking details from a notification for %s", async role => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(notifications())
    .mockResolvedValueOnce({ items: [booking, { ...booking, id: "18", resource: { ...booking.resource!, name: "Another room" } }] });
  render(view(auth(request as ApiRequest, "1", role)));
  (await screen.findByRole("link", { name: "View booking" })).focus();
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { name: "Study room" });
  expect(screen.getByText("Cancelled")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Another room" })).toBeNull();
  expect(screen.queryByRole("button", { name: /Cancel reservation for/ })).toBeNull();
  const card = screen.getByRole("heading", { name: "Study room" }).closest("article")!;
  expect(within(card).queryByRole("link", { name: "Check in" })).toBeNull();
  expect(request).toHaveBeenLastCalledWith("/v1/reservations", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(request).toHaveBeenCalledTimes(2);
});

it("links a room reminder to the current booking too", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(notifications({ ...notice, eventType: "ROOM_CHECKIN_REMINDER" }));
  render(view(auth(request as ApiRequest)));
  expect((await screen.findByRole("link", { name: "View booking" })).getAttribute("href")).toBe("/my-reservations?reservationId=17");
});

it.each([undefined, 17, "", "https://example.com", "17/other"])("does not create a booking link from an invalid ID: %s", async reservationId => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(notifications({ ...notice, payload: { reservationId } }));
  render(view(auth(request as ApiRequest)));
  await screen.findByText("Booking link unavailable.");
  expect(screen.queryByRole("link", { name: "View booking" })).toBeNull();
});

it("shows an expired booking's current status without cancellation or check-in controls", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue({ items: [{ ...booking, status: "EXPIRED" }] });
  render(view(auth(request as ApiRequest), "/my-reservations?reservationId=17"));
  await screen.findByText("Expired");
  expect(screen.queryByRole("button", { name: /Cancel reservation for/ })).toBeNull();
  const card = screen.getByRole("heading", { name: "Study room" }).closest("article")!;
  expect(within(card).queryByRole("link", { name: "Check in" })).toBeNull();
});

it("shows the same unavailable state for a missing or another account's booking", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue({ items: [{ ...booking, id: "18" }] });
  render(view(auth(request as ApiRequest), "/my-reservations?reservationId=17"));
  await screen.findByRole("heading", { name: "This booking is no longer available." });
  expect(screen.queryByRole("heading", { name: "Study room" })).toBeNull();
  expect(screen.queryByText("No reservations yet.")).toBeNull();
});

it("offers retry on a failed booking check instead of claiming the booking is missing", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockRejectedValueOnce(new Error("Unavailable"))
    .mockResolvedValueOnce({ items: [booking] });
  render(view(auth(request as ApiRequest), "/my-reservations?reservationId=17"));
  await screen.findByRole("alert");
  expect(screen.queryByText("This booking is no longer available.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("Cancelled");
});

it("clears old booking details immediately when accounts change and ignores late responses", async () => {
  let resolve!: (value: unknown) => void;
  const first = vi.fn<ApiRequest>().mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  const second = vi.fn<ApiRequest>().mockResolvedValue({ items: [] });
  const rendered = render(view(auth(first as ApiRequest), "/my-reservations?reservationId=17"));
  rendered.rerender(view(auth(second as ApiRequest, "2"), "/my-reservations?reservationId=17"));
  await screen.findByText("This booking is no longer available.");
  await act(async () => resolve({ items: [booking] }));
  expect(screen.queryByRole("heading", { name: "Study room" })).toBeNull();
});

it("returns to the complete reservation list using View all reservations", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValue({ items: [booking, { ...booking, id: "18", resource: null }] });
  render(view(auth(request as ApiRequest), "/my-reservations?reservationId=17"));
  await screen.findByRole("heading", { name: "Study room" });
  await user.click(screen.getByRole("link", { name: "View all reservations" }));
  await screen.findByRole("heading", { name: "Resource 3" });
  expect(screen.getByRole("heading", { name: "My Reservations" })).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(2);
});
