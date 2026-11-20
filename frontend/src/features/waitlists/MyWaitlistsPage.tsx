import { useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/context";
import { formatDateTime, formatTimeRange } from "../reservations/format";
import {
  acceptOffer, declineOffer, joinWaitlist, leaveWaitlist, listPendingOffers, listWaitlists,
  type JoinWaitlistInput, type PendingOffer, type PersonalOffers, type PersonalWaitlists, type WaitlistEntry,
} from "./api";
import { JoinWaitlistForm } from "./JoinWaitlistForm";

export function MyWaitlistsPage() {
  const { user } = useAuth();
  return user ? <WaitlistsSession key={user.id} /> : null;
}

function WaitlistsSession() {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0 } } }));
  useEffect(() => () => client.clear(), [client]);
  return <QueryClientProvider client={client}><WaitlistsContent /></QueryClientProvider>;
}

type PendingAction = { kind: "join" } | { kind: "leave" | "accept" | "decline"; entryId: string };

function errorMessage(error: unknown, offerAction = false) {
  if (error instanceof ApiError && (error.status === 0 || error.status >= 500)) {
    if (offerAction) return "We couldn’t confirm your offer action. Please try again.";
    return "The waitlist service is temporarily unavailable. Please try again.";
  }
  return error instanceof Error ? error.message : "The request failed. Please try again.";
}

function WaitlistsContent() {
  const { user, request } = useAuth();
  const [params] = useSearchParams();
  const client = useQueryClient();
  const queryKey = ["personal-waitlists", user?.id];
  const offersKey = ["personal-waitlist-offers", user?.id];
  const query = useQuery({ queryKey, queryFn: ({ signal }) => listWaitlists(request, signal) });
  const offers = useQuery({
    queryKey: offersKey,
    queryFn: ({ signal }) => listPendingOffers(request, signal),
  });
  const offersByEntryId = new Map(offers.data?.items.map(offer => [offer.waitlistEntryId, offer]));
  const now = Date.now();
  const [pending, setPending] = useState<PendingAction | null>(null);
  const pendingRef = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const [notice, setNotice] = useState<{ text: string; accepted?: true } | null>(null);
  const [failure, setFailure] = useState<{ error: unknown; offerAction: boolean } | null>(null);
  const resourceParam = params.get("resourceId") ?? "";
  const resourceId = /^[1-9]\d*$/.test(resourceParam) ? Number(resourceParam) : NaN;
  const selected = Number.isSafeInteger(resourceId) && resourceId > 0;
  const resourceName = params.get("name")?.trim() || `Resource ${resourceParam}`;

  function refreshLists() {
    return Promise.all([query.refetch(), offers.refetch()]);
  }

  async function runAction(action: PendingAction, operation: () => Promise<void>) {
    if (pendingRef.current) return;
    pendingRef.current = true;
    setPending(action);
    setNotice(null);
    setFailure(null);
    const offerAction = action.kind === "accept" || action.kind === "decline";
    try {
      await operation();
    } catch (error) {
      if (!mounted.current || (error instanceof DOMException && error.name === "AbortError")) return;
      setFailure({ error, offerAction });
      // Reconcile duplicates and entries changed since the last read.
      if (error instanceof ApiError && [404, 409].includes(error.status)) {
        if (offerAction) await refreshLists();
        else await client.invalidateQueries({ queryKey });
      }
    } finally {
      pendingRef.current = false;
      if (mounted.current) setPending(null);
    }
  }

  function change(action: PendingAction, operation: () => Promise<WaitlistEntry>) {
    return runAction(action, async () => {
      const entry = await operation();
      if (!mounted.current) return;
      // Cancel older reads before applying a confirmed mutation result.
      await client.cancelQueries({ queryKey });
      if (!mounted.current) return;
      client.setQueryData<PersonalWaitlists>(queryKey, old => ({ items: [
        ...(old?.items ?? []).filter(item => item.id !== entry.id),
        ...(entry.status === "CANCELLED" ? [] : [entry]),
      ] }));
      setNotice({ text: entry.status === "CANCELLED" ? "You left the waitlist." : "You joined the waitlist. This is not a reservation." });
      await client.invalidateQueries({ queryKey });
    });
  }

  function respondToOffer(kind: "accept" | "decline", offer: PendingOffer) {
    return runAction({ kind, entryId: offer.waitlistEntryId }, async () => {
      if (Date.parse(offer.expiresAt) <= Date.now()) {
        throw new ApiError(409, "OFFER_EXPIRED", "This offer has expired.");
      }
      if (kind === "accept") await acceptOffer(request, offer.offerId);
      else await declineOffer(request, offer.offerId);
      if (!mounted.current) return;

      await client.cancelQueries({ queryKey: offersKey });
      if (!mounted.current) return;
      client.setQueryData<PersonalOffers>(offersKey, old => old && ({
        items: old.items.filter(item => item.offerId !== offer.offerId),
      }));
      setNotice(kind === "accept"
        ? { text: "Offer accepted. Your reservation is confirmed.", accepted: true }
        : { text: "Offer declined." });
      await refreshLists();
    });
  }

  return <section className="page-container space-y-6 min-w-0 [overflow-wrap:anywhere]" aria-labelledby="waitlists-title">
    <header className="page-heading">
      <h1 id="waitlists-title">My Waitlists</h1>
      <p>Your active entries and positions for each exact resource and time interval.</p>
    </header>
    <p role="status" aria-live="polite">{notice?.text}{notice?.accepted && <> <Link to="/my-reservations">View My Reservations</Link></>}</p>
    {failure !== null && <div role="alert" className="error-alert">
      <p>{errorMessage(failure.error, failure.offerAction)}</p>
      {failure.error instanceof ApiError && failure.error.code === "RESOURCE_ALREADY_AVAILABLE" && selected &&
        <Link to={`/reserve?${new URLSearchParams({ resourceId: String(resourceId), name: resourceName })}`}>Book the available time</Link>}
    </div>}
    {selected ? <JoinWaitlistForm key={`${resourceParam}:${params.get("desiredStart")}:${params.get("desiredEnd")}`}
      resourceId={resourceId} resourceName={resourceName}
      initialStart={params.get("desiredStart") ?? undefined} initialEnd={params.get("desiredEnd") ?? undefined}
      entries={query.data?.items ?? []} busy={pending !== null}
      onJoin={(input: JoinWaitlistInput) => change({ kind: "join" }, () => joinWaitlist(request, input))} /> :
      <div className="welcome-card"><p>{resourceParam ? "Choose a valid resource from the catalog to join a waitlist." : "Choose a resource to join its waitlist."}</p>
        <Link to="/resources">Browse catalog</Link></div>}
    <div className="flex flex-wrap items-center justify-between gap-4">
      <h2>Active entries</h2>
      <button type="button" className="button secondary-button"
        disabled={query.isFetching || offers.isFetching || pending !== null}
        onClick={() => void refreshLists()}>Refresh waitlists</button>
    </div>
    {query.isFetching && <p role="status">{query.data ? "Updating waitlists..." : "Loading waitlists..."}</p>}
    {query.isError && <div role="alert" className="error-alert">
      <p>{query.data ? "Entries and positions below may be out of date. " : "Could not load your waitlists. "}{errorMessage(query.error)}</p>
      <button className="button secondary-button" type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>Retry loading waitlists</button>
    </div>}
    {offers.isError && <div role="alert" className="error-alert">
      <p>{offers.data ? "Offer details below may be out of date." : "Could not load your offer details."}</p>
      <button className="button secondary-button" type="button" disabled={offers.isFetching}
        onClick={() => void offers.refetch()}>Retry loading offers</button>
    </div>}
    {query.isSuccess && query.data.items.length === 0 && <p className="empty-state">No active waitlist entries.</p>}
    {query.data && query.data.items.length > 0 && <>
      <p className="muted">Times are in your local timezone. Refresh to see the latest positions and offers.</p>
      <ul className="space-y-4" aria-label="Your waitlists">
        {query.data.items.map(entry => {
          const offered = entry.status === "OFFERED";
          const offer = offered ? offersByEntryId.get(entry.id) : undefined;
          const expired = offer && Date.parse(offer.expiresAt) <= now;
          const label = expired ? "Offer expired" : offered ? "Offered" : "Waiting";
          const pendingKind = pending && "entryId" in pending && pending.entryId === entry.id ? pending.kind : null;

          return <li key={entry.id} className="welcome-card space-y-3">
            <h3 className="text-lg font-semibold"><Link to={`/resources/${encodeURIComponent(entry.resourceId)}`}>Resource {entry.resourceId}</Link></h3>
            <p>Requested time <time dateTime={entry.desiredStart}>{formatTimeRange(entry.desiredStart, entry.desiredEnd)}</time></p>
            <p>{label} · {entry.position === null ? "Position unavailable" : `Position ${entry.position}`}</p>
            {offer && <dl className="grid grid-cols-[8rem_1fr] gap-y-2">
              <dt className="font-semibold">Offered time</dt>
              <dd><time dateTime={offer.startTime}>{formatTimeRange(offer.startTime, offer.endTime)}</time></dd>
              <dt className="font-semibold">{expired ? "Expired at" : "Expires at"}</dt>
              <dd><time dateTime={offer.expiresAt}>{formatDateTime(offer.expiresAt)}</time></dd>
            </dl>}
            {offered && !offer && offers.isFetching && <p role="status">Loading offer details...</p>}
            {offered && !offer && offers.isSuccess && !offers.isFetching && <p>Offer details are unavailable.</p>}
            <div className="flex flex-wrap items-center gap-3">
              {offer && !expired && <>
                <button className="button primary-button w-auto! mt-0!" type="button" disabled={pending !== null}
                  onClick={() => void respondToOffer("accept", offer)}>
                  {pendingKind === "accept" ? "Accepting..." : "Accept offer"}
                </button>
                <button className="button secondary-button" type="button" disabled={pending !== null}
                  onClick={() => void respondToOffer("decline", offer)}>
                  {pendingKind === "decline" ? "Declining..." : "Decline offer"}
                </button>
              </>}
              <button className="button secondary-button" type="button" disabled={pending !== null}
                aria-label={`Leave waitlist for resource ${entry.resourceId}, entry ${entry.id}`}
                onClick={() => void change({ kind: "leave", entryId: entry.id }, () => leaveWaitlist(request, entry.id))}>
                {pendingKind === "leave" ? "Leaving..." : "Leave waitlist"}
              </button>
            </div>
          </li>;
        })}
      </ul>
    </>}
  </section>;
}
