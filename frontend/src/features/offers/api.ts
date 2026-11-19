import type { ApiRequest } from "../../api";
import { ApiError } from "../auth/api";

export interface OfferDetails {
  id: string;
  resourceId: string;
  status: "PENDING" | "CLAIMED" | "DECLINED" | "EXPIRED" | "INVALIDATED";
  startTime: string;
  endTime: string;
  readyAt: string;
  expiresAt: string;
  leaveRequestedAt: string | null;
  serverTime: string;
}

export function isOfferId(value: unknown): value is string {
  return typeof value === "string" && /^[1-9]\d{0,18}$/.test(value)
    && BigInt(value) <= 9223372036854775807n;
}

export async function getOfferDetails(request: ApiRequest, id: string, signal: AbortSignal): Promise<OfferDetails> {
  const offer = await request<OfferDetails>(`/v1/reservations/offers/${encodeURIComponent(id)}`, { signal });
  if (!offer || offer.id !== id || !isOfferId(offer.resourceId)
    || !["PENDING", "CLAIMED", "DECLINED", "EXPIRED", "INVALIDATED"].includes(offer.status)
    || ![offer.startTime, offer.endTime, offer.readyAt, offer.expiresAt, offer.serverTime]
      .every(value => typeof value === "string" && Number.isFinite(Date.parse(value)))
    || !(offer.leaveRequestedAt === null || (typeof offer.leaveRequestedAt === "string" && Number.isFinite(Date.parse(offer.leaveRequestedAt))))
    || Date.parse(offer.endTime) <= Date.parse(offer.startTime)
    || Date.parse(offer.expiresAt) <= Date.parse(offer.readyAt)) {
    throw new ApiError(0, "INVALID_RESPONSE", "This offer could not be checked. Please retry.");
  }
  return offer;
}
