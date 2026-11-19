import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/context";
import { getNotifications } from "./api";
import { useNotificationStatus } from "./statusContext";

export function NotificationAlerts() {
  const { user, status } = useAuth();
  return user && status === "authenticated" ? <AlertsSession key={user.id} /> : null;
}

function AlertsSession() {
  const { request } = useAuth();
  const { updateUnread, registerRefresh } = useNotificationStatus();
  const [popup, setPopup] = useState(0);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const paused = hovered || focused;
  const popupElement = useRef<HTMLElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let newestId: bigint | null = null;
    let sequence = 0;
    let checking = false;
    let refreshPending = false;
    let readRevision = 0;

    async function check() {
      checking = true;
      const revision = readRevision;
      try {
        const result = await getNotifications(request, controller.signal);
        if (controller.signal.aborted || revision !== readRevision) return;
        updateUnread(typeof result.hasUnread === "boolean" ? result.hasUnread : null);
        // IDs stay strings in API responses because they can exceed JavaScript's
        // safe integer range. The first successful page establishes the baseline.
        const ids = result.items.map(item => BigInt(item.id));
        const previousId = newestId;
        newestId = ids.reduce((highest, id) => id > highest ? id : highest, newestId ?? 0n);
        const hasNew = previousId !== null && result.items.some((item, index) =>
          ids[index] > previousId && item.readAt === null &&
          (item.eventType !== "OFFER_READY" ||
            (typeof item.payload.expiresAt === "string" && Date.parse(item.payload.expiresAt) > Date.now())),
        );
        if (hasNew) {
          setPopup(++sequence);
          // Other alert displays can listen without making more API requests.
          window.dispatchEvent(new Event("allocat:notification-arrived"));
        }
      } catch {
        if (!controller.signal.aborted && revision === readRevision) updateUnread(null);
        // A failed check must not trigger an alert or reset the baseline.
        // The notification page provides errors and a manual retry.
      } finally {
        checking = false;
        if (!controller.signal.aborted) {
          const delay = refreshPending ? 0 : 30_000;
          refreshPending = false;
          timer = window.setTimeout(() => void check(), delay);
        }
      }
    }

    const refresh = () => {
      // A response requested before mark-read cannot answer the new unread state.
      readRevision++;
      updateUnread(null);
      if (checking) {
        refreshPending = true;
      } else {
        window.clearTimeout(timer);
        void check();
      }
    };
    const unregisterRefresh = registerRefresh(refresh);
    void check();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      unregisterRefresh();
    };
  }, [request, updateUnread, registerRefresh]);

  useEffect(() => {
    if (!popup || paused || !visible) return;
    const timer = window.setTimeout(() => setPopup(0), 5_000);
    return () => window.clearTimeout(timer);
  }, [popup, paused, visible]);

  // Start the dismissal clock when a background tab becomes visible.
  useEffect(() => {
    const update = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  function dismiss(restoreFocus: boolean) {
    if (restoreFocus && popupElement.current?.contains(document.activeElement)) {
      const previous = returnFocus.current;
      if (previous?.isConnected) previous.focus({ preventScroll: true });
      // The previous control may have disappeared or become disabled.
      if (!previous || document.activeElement !== previous) {
        const fallback = document.querySelector<HTMLElement>('a[href="/notifications"]')
          ?? document.getElementById("main-content");
        fallback?.focus({ preventScroll: true });
      }
    }
    returnFocus.current = null;
    setPopup(0);
    setHovered(false);
    setFocused(false);
  }

  return popup ? <aside ref={popupElement} aria-label="New notification" className="fixed bottom-4 right-4 z-50 max-w-[calc(100vw-2rem)] rounded-lg border border-accent bg-surface p-4 text-on-surface shadow-lg"
    onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
    onFocus={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) {
        returnFocus.current = event.relatedTarget instanceof HTMLElement ? event.relatedTarget : null;
      }
      setFocused(true);
    }}
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false); }}
    onKeyDown={event => {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); dismiss(true); }
    }}>
    <p role="status">You have new booking updates.</p>
    <div className="mt-3 flex flex-wrap items-center gap-4">
      <Link to="/notifications" onClick={() => {
        dismiss(false);
        // The page may already be open, in which case routing won't remount it.
        document.getElementById("notifications-title")?.focus({ preventScroll: true });
      }}>View notifications</Link>
      <button type="button" className="button secondary-button" onClick={() => dismiss(true)}>Dismiss</button>
    </div>
  </aside> : null;
}
