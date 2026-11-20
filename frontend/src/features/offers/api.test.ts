import { expect, it, vi } from "vitest";
import type { ApiRequest } from "../../api";
import { getOfferDetails, isOfferId, type OfferDetails } from "./api";

const offer: OfferDetails = {
  id: "9223372036854775807", resourceId: "12", status: "PENDING",
  startTime: "2030-01-06T15:00:00Z", endTime: "2030-01-06T16:00:00Z",
  readyAt: "2030-01-05T14:00:00Z", expiresAt: "2030-01-05T14:05:00Z",
  serverTime: "2030-01-05T14:01:00Z", leaveRequestedAt: null,
};

it("requests the exact large offer ID using the authenticated request and cancellation signal", async () => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(offer);
  const signal = new AbortController().signal;
  await expect(getOfferDetails(request as ApiRequest, offer.id, signal)).resolves.toBe(offer);
  expect(request).toHaveBeenCalledExactlyOnceWith(`/v1/reservations/offers/${offer.id}`, { signal });
});

it.each([undefined, "0", "-1", "12/other", "9223372036854775808"])("rejects an invalid offer route ID: %s", id => {
  expect(isOfferId(id)).toBe(false);
});

it.each([null, {}, { ...offer, id: "13" }, { ...offer, status: "UNKNOWN" }, { ...offer, expiresAt: "bad" }, { ...offer, resourceId: "//example.com" }])("rejects unusable offer details: %j", async response => {
  const request = vi.fn<ApiRequest>().mockResolvedValue(response);
  await expect(getOfferDetails(request as ApiRequest, offer.id, new AbortController().signal)).rejects.toMatchObject({ code: "INVALID_RESPONSE" });
});
