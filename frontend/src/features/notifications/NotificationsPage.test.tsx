import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import App from "../../App";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import type { NotificationItem } from "./api";

const notice: NotificationItem = {
  id: "42", eventType: "BOOKING_CONFIRMED", eventId: "17",
  payload: { reservationId: "17", startTime: "2026-11-20T15:00:00Z", endTime: "2026-11-20T16:00:00Z" },
  createdAt: "2026-11-19T15:00:00Z", readAt: null,
};
const page = (items: NotificationItem[] = [], hasMore = false, offset = 0) => ({ items, hasMore, offset, limit: 20, hasUnread: items.some(item => item.readAt === null) });
function auth(request: ApiRequest, role: "student" | "administrator" | "anonymous" = "student", id = "1"): AuthState {
  return {
    user: role === "anonymous" ? null : { id, name: "User", email: "user@example.com", role },
    status: role === "anonymous" ? "anonymous" : "authenticated", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
}
function view(value: AuthState) {
  return <MemoryRouter initialEntries={["/notifications"]}><AuthContext.Provider value={value}><App /></AuthContext.Provider></MemoryRouter>;
}
afterEach(cleanup);

it.each(["student", "administrator"] as const)("shows the page and account navigation for %s", async role => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(page([notice]));
  render(view(auth(request as ApiRequest, role)));
  await screen.findByRole("heading", { name: "Booking confirmed" });
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Notifications", level: 1 }));
  expect(screen.getByRole("link", { name: "Notifications" }).getAttribute("aria-current")).toBe("page");
  expect(request).toHaveBeenCalledWith("/v1/notifications?limit=20&offset=0", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("sends visitors to sign in without requesting private notifications", () => {
  const request = vi.fn<ApiRequest>();
  render(view(auth(request as ApiRequest, "anonymous")));
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
});

it("shows loading before the empty state", async () => {
  let resolve!: (value: unknown) => void;
  const request = vi.fn<ApiRequest>().mockImplementation(() => new Promise(done => { resolve = done; }));
  render(view(auth(request as ApiRequest)));
  expect(screen.getByRole("status").textContent).toBe("Loading notifications...");
  expect(screen.queryByText("No notifications yet.")).toBeNull();
  await act(async () => resolve(page()));
  await screen.findByText("No notifications yet.");
});

it("allows retrying a failed request using the keyboard", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockRejectedValueOnce(new Error("Unavailable")).mockResolvedValueOnce(page([notice]));
  render(view(auth(request as ApiRequest)));
  await screen.findByRole("alert");
  expect(screen.queryByText("No notifications yet.")).toBeNull();
  screen.getByRole("button", { name: "Retry" }).focus();
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { name: "Booking confirmed" });
});

it("moves between pages with keyboard buttons and preserves server ordering", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>()
    .mockResolvedValueOnce(page([notice, { ...notice, id: "43", eventType: "OFFER_READY" }], true))
    .mockResolvedValueOnce(page([{ ...notice, id: "44", eventType: "ROOM_CHECKIN_REMINDER" }], false, 20))
    .mockResolvedValue(page([notice], true));
  render(view(auth(request as ApiRequest)));
  await screen.findByRole("heading", { name: "Offer ready" });
  expect(screen.getAllByRole("heading", { level: 2 }).map(node => node.textContent)).toEqual(["Booking confirmed", "Offer ready"]);
  expect((screen.getByRole("button", { name: "Previous" }) as HTMLButtonElement).disabled).toBe(true);
  screen.getByRole("button", { name: "Next" }).focus();
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { name: "Room check-in reminder" });
  expect(screen.queryByRole("heading", { name: "Offer ready" })).toBeNull();
  expect(request).toHaveBeenCalledWith("/v1/notifications?limit=20&offset=20", expect.anything());
  expect((screen.getByRole("button", { name: "Next" }) as HTMLButtonElement).disabled).toBe(true);
  await user.click(screen.getByRole("button", { name: "Previous" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(3));
  await screen.findByText("Page 1");
});

it("clears the previous account's list immediately when accounts change", async () => {
  const first = vi.fn<ApiRequest>().mockResolvedValue(page([notice]));
  let resolve!: (value: unknown) => void;
  const second = vi.fn<ApiRequest>().mockImplementation(() => new Promise(done => { resolve = done; }));
  const rendered = render(view(auth(first as ApiRequest)));
  await screen.findByRole("heading", { name: "Booking confirmed" });
  rendered.rerender(view(auth(second as ApiRequest, "administrator", "2")));
  expect(screen.queryByRole("heading", { name: "Booking confirmed" })).toBeNull();
  await act(async () => resolve(page()));
  await screen.findByText("No notifications yet.");
});

it("ignores a previous account's response that arrives after switching", async () => {
  let resolve!: (value: unknown) => void;
  const first = vi.fn<ApiRequest>().mockImplementation(() => new Promise(done => { resolve = done; }));
  const second = vi.fn<ApiRequest>().mockResolvedValue(page());
  const rendered = render(view(auth(first as ApiRequest)));
  rendered.rerender(view(auth(second as ApiRequest, "student", "2")));
  await screen.findByText("No notifications yet.");
  await act(async () => resolve(page([notice])));
  expect(screen.queryByRole("heading", { name: "Booking confirmed" })).toBeNull();
});

it.each(["student", "administrator"] as const)("marks only the selected notification read for %s using the keyboard", async role => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page([
    notice, { ...notice, id: "43", eventType: "OFFER_READY" },
  ])).mockResolvedValueOnce({ ...notice, readAt: "2026-11-19T16:00:00Z" });
  render(view(auth(request as ApiRequest, role)));
  const card = (await screen.findByRole("heading", { name: "Booking confirmed" })).closest("article")!;
  const otherCard = screen.getByRole("heading", { name: "Offer ready" }).closest("article")!;
  expect(within(card).getByText("Unread")).toBeTruthy();
  within(card).getByRole("button", { name: "Mark as read" }).focus();
  await user.keyboard("{Enter}");
  const readLabel = await within(card).findByText("Read");
  expect(within(card).queryByRole("button", { name: "Mark as read" })).toBeNull();
  expect(within(card).getByRole("status").textContent).toBe("Notification marked as read.");
  await waitFor(() => expect(document.activeElement).toBe(readLabel));
  expect(within(otherCard).getByText("Unread")).toBeTruthy();
  expect(request).toHaveBeenLastCalledWith("/v1/notifications/42/read", { method: "PATCH" });
});

it("shows read notifications without an unread dot or mark-read button", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(page([{ ...notice, readAt: "2026-11-19T16:00:00Z" }]));
  render(view(auth(request as ApiRequest)));
  await screen.findByText("Read");
  expect(screen.queryByText("Unread")).toBeNull();
  expect(screen.queryByRole("button", { name: "Mark as read" })).toBeNull();
});

it("keeps the unread marker while saving and prevents duplicate requests", async () => {
  let resolve!: (value: unknown) => void;
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page([notice]))
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  render(view(auth(request as ApiRequest)));
  const button = await screen.findByRole("button", { name: "Mark as read" });
  fireEvent.click(button); fireEvent.click(button);
  await screen.findByRole("button", { name: "Marking as read..." });
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("Unread")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(2);
  await act(async () => resolve({ ...notice, readAt: "2026-11-19T16:00:00Z" }));
  await screen.findByText("Read");
});

it("keeps a failed notification unread and allows retry", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page([notice]))
    .mockRejectedValueOnce(new Error("Unavailable"))
    .mockResolvedValueOnce({ ...notice, readAt: "2026-11-19T16:00:00Z" });
  render(view(auth(request as ApiRequest)));
  await user.click(await screen.findByRole("button", { name: "Mark as read" }));
  expect((await screen.findByRole("alert")).textContent).toContain("couldn't mark");
  expect(screen.getByText("Unread")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Mark as read" }));
  await screen.findByText("Read");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("ignores an old account's mark-read response after switching accounts", async () => {
  const user = userEvent.setup();
  let resolve!: (value: unknown) => void;
  const first = vi.fn<ApiRequest>().mockResolvedValueOnce(page([notice]))
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  const second = vi.fn<ApiRequest>().mockResolvedValue(page([notice]));
  const rendered = render(view(auth(first as ApiRequest)));
  await user.click(await screen.findByRole("button", { name: "Mark as read" }));
  rendered.rerender(view(auth(second as ApiRequest, "student", "2")));
  await screen.findByRole("button", { name: "Mark as read" });
  await act(async () => resolve({ ...notice, readAt: "2026-11-19T16:00:00Z" }));
  expect(screen.getByText("Unread")).toBeTruthy();
  expect(screen.queryByText("Read")).toBeNull();
});

it("does not pull keyboard focus back if the user moves away while saving", async () => {
  const user = userEvent.setup();
  let resolve!: (value: unknown) => void;
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(page([notice]))
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  render(view(auth(request as ApiRequest)));
  await user.click(await screen.findByRole("button", { name: "Mark as read" }));
  const catalog = screen.getByRole("link", { name: "Catalog" });
  catalog.focus();
  await act(async () => resolve({ ...notice, readAt: "2026-11-19T16:00:00Z" }));
  await screen.findByText("Read");
  expect(document.activeElement).toBe(catalog);
});
