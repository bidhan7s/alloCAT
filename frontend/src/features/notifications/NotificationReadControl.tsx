import { useLayoutEffect, useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "../auth/context";
import { markNotificationRead, type NotificationItem, type NotificationsResponse } from "./api";
import { useNotificationStatus } from "./statusContext";

export function NotificationReadControl({ item }: { item: NotificationItem }) {
  const { user, request } = useAuth();
  const client = useQueryClient();
  const { refreshUnread } = useNotificationStatus();
  const submitting = useRef(false);
  const readLabel = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const queryKey = ["notifications", user?.id];
  const mutation = useMutation({
    mutationFn: () => markNotificationRead(request, item.id),
    onMutate: () => client.cancelQueries({ queryKey }),
    onSuccess: async result => {
      // A list request started before the update must not restore the unread dot.
      await client.cancelQueries({ queryKey });
      restoreFocus.current = document.activeElement === button.current;
      client.setQueriesData<NotificationsResponse>({ queryKey }, previous => previous ? {
        ...previous,
        items: previous.items.map(notification => notification.id === result.id
          ? { ...notification, readAt: result.readAt } : notification),
      } : previous);
      refreshUnread();
    },
  });

  useLayoutEffect(() => {
    // Move focus after the read label exists, only if the user stayed on the button.
    if (item.readAt !== null && restoreFocus.current) {
      readLabel.current?.focus();
      restoreFocus.current = false;
    }
  }, [item.readAt]);

  async function markRead() {
    if (submitting.current || item.readAt !== null) return;
    submitting.current = true;
    try {
      await mutation.mutateAsync();
    } catch {
      // Keep the unread state and show an error so the user can retry.
    } finally {
      submitting.current = false;
    }
  }

  return <div className="mt-2">
    <div className="flex flex-wrap items-center gap-3">
      {item.readAt === null ? <>
        <span className="inline-flex items-center gap-2 font-semibold text-primary">
          <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-full bg-primary" />Unread
        </span>
        <button ref={button} type="button" className="button secondary-button" disabled={mutation.isPending} onClick={() => void markRead()}>
          {mutation.isPending ? "Marking as read..." : "Mark as read"}
        </button>
      </> : <span ref={readLabel} tabIndex={-1} className="text-sm text-on-surface/70">Read</span>}
    </div>
    <p role="status" className="text-sm">{mutation.isSuccess && item.readAt !== null ? "Notification marked as read." : ""}</p>
    {mutation.isError && <p role="alert" className="mt-2 text-error">We couldn't mark this notification as read. Try again.</p>}
  </div>;
}
