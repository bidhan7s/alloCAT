import { useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { useAuth } from "../auth/context";
import { ApiError } from "../auth/api";
import { formatTimeRange } from "../reservations/format";
import { getOfferDetails, isOfferId } from "./api";

export function OfferDetailsPage() {
  const { user, status } = useAuth();
  const { offerId = "" } = useParams();
  return user && status === "authenticated"
    ? <OfferSession key={JSON.stringify([user.id, offerId])} offerId={offerId} /> : null;
}

function OfferSession({ offerId }: { offerId: string }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  }));
  useEffect(() => () => client.clear(), [client]);
  return <QueryClientProvider client={client}><OfferContent offerId={offerId} /></QueryClientProvider>;
}

function OfferContent({ offerId }: { offerId: string }) {
  const { user, request } = useAuth();
  const heading = useRef<HTMLHeadingElement>(null);
  const [clockTick, setClockTick] = useState(0);
  const validId = isOfferId(offerId);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, []);
  const query = useQuery({
    queryKey: ["owned-offer", user?.id, offerId],
    enabled: validId,
    queryFn: async ({ signal }) => ({
      offer: await getOfferDetails(request, offerId, signal), receivedAt: performance.now(),
    }),
    refetchInterval: 30_000,
  });
  const data = query.data;
  const unavailable = !validId || (query.error instanceof ApiError && [403, 404].includes(query.error.status));
  const offer = unavailable ? undefined : data?.offer;
  // Advance server time by elapsed time, independent of the computer's wall clock.
  const serverNow = data ? Date.parse(data.offer.serverTime) + Math.max(0, performance.now() - data.receivedAt) : 0;
  const expired = offer?.status === "EXPIRED" || (offer?.status === "PENDING" && serverNow >= Date.parse(offer.expiresAt));

  useEffect(() => {
    if (!data || data.offer.status !== "PENDING") return;
    const remaining = Date.parse(data.offer.expiresAt) - Date.parse(data.offer.serverTime)
      - Math.max(0, performance.now() - data.receivedAt);
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => setClockTick(value => value + 1), Math.min(remaining, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [data, clockTick]);

  const status = offer?.status === "CLAIMED" ? "Offer already accepted."
    : offer?.status === "DECLINED" ? "Offer declined."
    : offer?.status === "INVALIDATED" ? "This offer is no longer available."
    : expired ? "This offer has expired."
    : offer?.leaveRequestedAt ? "You have left this waitlist. This offer is no longer available."
    : "Offer pending.";

  return <section className="page-container min-w-0 [overflow-wrap:anywhere]" aria-labelledby="offer-title" aria-busy={query.isFetching}>
    <header className="page-heading">
      <h1 ref={heading} tabIndex={-1} id="offer-title">Offer details</h1>
      <p>Current details for your waitlist offer.</p>
    </header>
    <p className="mb-4 flex flex-wrap gap-4">
      <Link to="/notifications">Back to notifications</Link>
      <Link to="/my-reservations">View my reservations</Link>
    </p>
    <p role="status" className="mb-4 text-sm">{query.isFetching ? data ? "Updating offer..." : "Loading offer..." : ""}</p>
    {unavailable && <div className="empty-state">
      <h2>This offer is no longer available.</h2>
      <p className="mt-2">It may no longer exist or may not be available to this account.</p>
    </div>}
    {query.isError && !unavailable && <div role="alert" className="mb-6 rounded-md border border-error bg-error-container p-4 text-primary">
      <p>{data ? "We couldn't refresh this offer. These details may be out of date." : "We couldn't check this offer. Please try again."}</p>
      <button type="button" className="button secondary-button mt-3" disabled={query.isFetching} onClick={() => void query.refetch()}>Retry</button>
    </div>}
    {offer && <article className="rounded-lg border border-on-surface/20 bg-surface p-6">
      <h2 className="text-lg font-semibold text-primary">Resource {offer.resourceId}</h2>
      <p role="status" className="mt-2 font-semibold">{status}</p>
      <dl className="mt-4 space-y-2">
        <dt className="font-semibold">Offered time</dt>
        <dd>{formatTimeRange(offer.startTime, offer.endTime)}</dd>
        <dt className="font-semibold">Response deadline</dt>
        <dd><time dateTime={offer.expiresAt}>{new Date(offer.expiresAt).toLocaleString()}</time></dd>
      </dl>
      <p className="mt-3 text-sm">Times are in your local timezone.</p>
      <Link className="mt-4 inline-block" to={`/resources/${encodeURIComponent(offer.resourceId)}`}>View resource</Link>
    </article>}
  </section>;
}
