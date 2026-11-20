import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import App from "../../App";
import type { ApiRequest } from "../../api";
import { AuthContext, type AuthState } from "../auth/context";
import { ApiError } from "../auth/api";
import type { OfferDetails } from "../offers/api";
import type { NotificationItem } from "./api";

const notice: NotificationItem = {
  id: "42", eventId: "17", eventType: "OFFER_READY",
  // The saved event information must not decide the offer's current status.
  payload: { offerId: "17", expiresAt: "2099-01-01T00:00:00Z" },
  createdAt: "2026-11-19T15:00:00Z", readAt: null,
};
const notifications = (payload = notice.payload) => ({ items: [{ ...notice, payload }], limit: 20, offset: 0, hasMore: false, hasUnread: true });
const offer: OfferDetails = {
  id: "17", resourceId: "12", status: "PENDING",
  startTime: "2030-01-06T15:00:00Z", endTime: "2030-01-06T16:00:00Z",
  readyAt: "2030-01-05T14:00:00Z", expiresAt: "2030-01-05T14:05:00Z",
  serverTime: "2030-01-05T14:06:00Z", leaveRequestedAt: null,
};
function mount(request: ApiRequest, role: "student" | "administrator" = "student") {
  const value: AuthState = {
    user: { id: "1", name: "User", email: "user@example.com", role },
    status: "authenticated", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
  return render(<MemoryRouter initialEntries={["/notifications"]}><AuthContext.Provider value={value}><App /></AuthContext.Provider></MemoryRouter>);
}
afterEach(cleanup);

it.each(["student", "administrator"] as const)("opens the current expired offer by keyboard for %s rather than trusting the notification", async role => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(notifications()).mockResolvedValueOnce(offer);
  mount(request as ApiRequest, role);
  (await screen.findByRole("link", { name: "View offer" })).focus();
  await user.keyboard("{Enter}");
  await screen.findByText("This offer has expired.");
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Offer details" }));
  expect(request).toHaveBeenLastCalledWith("/v1/reservations/offers/17", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(request).toHaveBeenCalledTimes(2);
  expect(request.mock.calls.every(([, options]) => !options?.method)).toBe(true);
});

it.each([undefined, 17, "", "0", "-1", "17/other", "https://example.com", "9223372036854775808"])("shows unavailable instead of constructing a link for invalid offer ID %s", async offerId => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(notifications({ offerId }));
  mount(request as ApiRequest);
  await screen.findByText("Offer link unavailable.");
  expect(screen.queryByRole("link", { name: "View offer" })).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it("preserves a large offer ID exactly when opening its details", async () => {
  const user = userEvent.setup();
  const id = "9223372036854775807";
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(notifications({ offerId: id }))
    .mockResolvedValueOnce({ ...offer, id, status: "CLAIMED" });
  mount(request as ApiRequest);
  const link = await screen.findByRole("link", { name: "View offer" });
  expect(link.getAttribute("href")).toBe(`/offers/${id}`);
  await user.click(link);
  await screen.findByText("Offer already accepted.");
  expect(request).toHaveBeenLastCalledWith(`/v1/reservations/offers/${id}`, expect.anything());
});

it("handles an offer that no longer belongs to the account as unavailable", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(notifications())
    .mockRejectedValueOnce(new ApiError(404, "OFFER_NOT_FOUND", "Missing"));
  mount(request as ApiRequest);
  await user.click(await screen.findByRole("link", { name: "View offer" }));
  await screen.findByText("This offer is no longer available.");
  expect(screen.queryByRole("heading", { name: "Resource 12" })).toBeNull();
});

it("allows retry after an offer check fails without presenting it as expired", async () => {
  const user = userEvent.setup();
  const request = vi.fn<ApiRequest>().mockResolvedValueOnce(notifications())
    .mockRejectedValueOnce(new ApiError(503, "OFFER_CHECK_UNAVAILABLE", "Unavailable"))
    .mockResolvedValueOnce(offer);
  mount(request as ApiRequest);
  await user.click(await screen.findByRole("link", { name: "View offer" }));
  await screen.findByRole("alert");
  expect(screen.queryByText("This offer has expired.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("This offer has expired.");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
});
