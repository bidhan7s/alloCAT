import { ApiError, type ApiRequest } from "../../api";

export interface NotificationItem {
  id: string;
  eventType: "BOOKING_CONFIRMED" | "OFFER_READY" | "ROOM_CHECKIN_REMINDER";
  eventId: string;
  payload: Record<string, unknown>;
  createdAt: string;
  readAt: string | null;
}

export interface NotificationsResponse {
  items: NotificationItem[];
  limit: number;
  offset: number;
  hasMore: boolean;
  hasUnread: boolean;
}

export async function getNotifications(
  request: ApiRequest,
  signal: AbortSignal,
  offset = 0,
): Promise<NotificationsResponse> {
  const result = await request<NotificationsResponse>(`/v1/notifications?limit=20&offset=${offset}`, { signal });
  if (!result || typeof result.hasUnread !== "boolean") {
    throw new ApiError(0, "INVALID_RESPONSE", "Notifications could not be checked. Please try again.");
  }
  return result;
}

export function markNotificationRead(
  request: ApiRequest,
  notificationId: string,
): Promise<NotificationItem> {
  return request<NotificationItem>(
    `/v1/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: "PATCH" },
  );
}
