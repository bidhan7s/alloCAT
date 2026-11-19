import type { ApiRequest } from "../../api";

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
  // SCRUM-95 currently omits this field. Missing means unknown, not all read.
  hasUnread?: boolean;
}

export function getNotifications(
  request: ApiRequest,
  signal: AbortSignal,
  offset = 0,
): Promise<NotificationsResponse> {
  return request<NotificationsResponse>(`/v1/notifications?limit=20&offset=${offset}`, { signal });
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
