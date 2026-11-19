import { useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/context";
import { isOfferId } from "../offers/api";
import { formatTimeRange } from "../reservations/format";
import { getNotifications, type NotificationItem } from "./api";
import { NotificationReadControl } from "./NotificationReadControl";

const titles: Record<NotificationItem["eventType"], string> = {
  BOOKING_CONFIRMED: "Booking confirmed",
  OFFER_READY: "Offer ready",
  ROOM_CHECKIN_REMINDER: "Room check-in reminder",
};

export function NotificationsPage() {
  const { user, status } = useAuth();
  return user && status === "authenticated" ? <NotificationsSession key={user.id} /> : null;
}

function NotificationsSession() {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  }));
  useEffect(() => () => client.clear(), [client]);
  return <QueryClientProvider client={client}><NotificationsContent /></QueryClientProvider>;
}

function NotificationsContent() {
  const { user, request } = useAuth();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, []);
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: ["notifications", user?.id, offset],
    queryFn: ({ signal }) => getNotifications(request, signal, offset),
    refetchInterval: 30_000,
  });

  return <section className="page-container min-w-0 [overflow-wrap:anywhere]" aria-labelledby="notifications-title" aria-busy={query.isFetching}>
    <header className="page-heading">
      <h1 ref={heading} tabIndex={-1} id="notifications-title">Notifications</h1>
      <p>Your booking confirmations, offers, and room check-in reminders.</p>
    </header>
    <p role="status" className="mb-4 text-sm text-on-surface/70">
      {query.isFetching ? query.data ? "Updating notifications..." : "Loading notifications..." : ""}
    </p>
    {query.isError && <div role="alert" className="mb-6 rounded-md border border-error bg-error-container p-4 text-primary">
      <p>{query.data
        ? "We couldn't refresh your notifications. These updates may be out of date."
        : "We couldn't load your notifications. Please try again."}</p>
      <button type="button" className="button secondary-button mt-4" disabled={query.isFetching} onClick={() => void query.refetch()}>Retry</button>
    </div>}
    {query.isSuccess && query.data.items.length === 0 && <div className="empty-state">
      <h2>{offset === 0 ? "No notifications yet." : "No more notifications."}</h2>
      <p className="mt-2">New booking updates will appear here.</p>
    </div>}
    {query.data && query.data.items.length > 0 && <>
      <p className="mb-4 text-sm text-on-surface/70">Newest first. Times are in your local timezone.</p>
      <ul className="space-y-4" aria-label="Your notifications">
        {query.data.items.map(item => <li key={item.id}>
          <article className="rounded-lg border border-on-surface/20 bg-surface p-4">
            <h2 className="text-lg font-semibold text-primary">{titles[item.eventType] ?? "Booking update"}</h2>
            <NotificationReadControl item={item} />
            <p className="mt-2 text-sm">Received <NotificationTime value={item.createdAt} /></p>
            {typeof item.payload.startTime === "string" && typeof item.payload.endTime === "string" &&
              <p className="mt-2">{formatTimeRange(item.payload.startTime, item.payload.endTime)}</p>}
            {(item.eventType === "BOOKING_CONFIRMED" || item.eventType === "ROOM_CHECKIN_REMINDER") && (
              typeof item.payload.reservationId === "string" && /^[1-9]\d*$/.test(item.payload.reservationId)
                ? <Link className="mt-3 inline-block" to={`/my-reservations?reservationId=${encodeURIComponent(item.payload.reservationId)}`}>View booking</Link>
                : <p className="mt-3 text-sm">Booking link unavailable.</p>
            )}
            {item.eventType === "OFFER_READY" && (
              isOfferId(item.payload.offerId)
                ? <Link className="mt-3 inline-block" to={`/offers/${encodeURIComponent(item.payload.offerId)}`}>View offer</Link>
                : <p className="mt-3 text-sm">Offer link unavailable.</p>
            )}
          </article>
        </li>)}
      </ul>
    </>}
    <nav aria-label="Notification pages" className="mt-6 flex flex-wrap items-center gap-4">
      <button type="button" className="button secondary-button" disabled={offset === 0 || query.isFetching} onClick={() => setOffset(value => Math.max(0, value - 20))}>Previous</button>
      <span>Page {Math.floor(offset / 20) + 1}</span>
      <button type="button" className="button secondary-button" disabled={!query.isSuccess || !query.data.hasMore || query.isFetching} onClick={() => setOffset(value => value + 20)}>Next</button>
    </nav>
  </section>;
}

function NotificationTime({ value }: { value: string }) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? <>Time unavailable</> : <time dateTime={value}>{date.toLocaleString()}</time>;
}
