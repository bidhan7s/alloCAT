import { describe, expect, it, vi } from "vitest";

import type { ApiRequest } from "../../api";
import { getNotifications, markNotificationRead } from "./api";

describe("notification requests", () => {
  it.each([0, 20])("reads page offset %s using the authenticated request and cancellation signal", async offset => {
    const result = { items: [], limit: 20, offset, hasMore: false, hasUnread: false };
    const request = vi.fn<ApiRequest>().mockResolvedValue(result);
    const signal = new AbortController().signal;

    await expect(getNotifications(request as ApiRequest, signal, offset)).resolves.toBe(result);
    expect(request).toHaveBeenCalledExactlyOnceWith(`/v1/notifications?limit=20&offset=${offset}`, { signal });
  });

  it("starts at the first page by default", async () => {
    const request = vi.fn<ApiRequest>().mockResolvedValue({ hasUnread: false });
    const signal = new AbortController().signal;
    await getNotifications(request as ApiRequest, signal);
    expect(request).toHaveBeenCalledExactlyOnceWith("/v1/notifications?limit=20&offset=0", { signal });
  });

  it.each(["9223372036854775807", "42/other?x=1"])("marks the exact encoded ID %s read", async id => {
    const result = { id, readAt: "2026-11-19T15:00:00Z" };
    const request = vi.fn<ApiRequest>().mockResolvedValue(result);

    await expect(markNotificationRead(request as ApiRequest, id)).resolves.toBe(result);
    expect(request).toHaveBeenCalledExactlyOnceWith(
      `/v1/notifications/${encodeURIComponent(id)}/read`, { method: "PATCH" },
    );
  });

  it.each([
    new Error("Service unavailable"),
    new DOMException("Session ended", "AbortError"),
  ])("preserves errors and cancellation without retrying: $message", async error => {
    const request = vi.fn<ApiRequest>().mockRejectedValue(error);
    await expect(getNotifications(request as ApiRequest, new AbortController().signal)).rejects.toBe(error);
    await expect(markNotificationRead(request as ApiRequest, "42")).rejects.toBe(error);
    expect(request).toHaveBeenCalledTimes(2);
  });

  it.each([null, {}, { hasUnread: "false" }])("rejects a missing or invalid server unread status: %j", async result => {
    const request = vi.fn<ApiRequest>().mockResolvedValue(result);
    await expect(getNotifications(request as ApiRequest, new AbortController().signal)).rejects.toMatchObject({
      code: "INVALID_RESPONSE", status: 0,
    });
  });
});
