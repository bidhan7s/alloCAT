import { useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/context";
import { formatTimeRange } from "../reservations/format";
import { joinWaitlist, leaveWaitlist, listWaitlists, type JoinWaitlistInput, type PersonalWaitlists, type WaitlistEntry } from "./api";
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

function errorMessage(error: unknown) {
  if (error instanceof ApiError && (error.status === 0 || error.status >= 500)) {
    return "The waitlist service is temporarily unavailable. Please try again.";
  }
  return error instanceof Error ? error.message : "The request failed. Please try again.";
}

function WaitlistsContent() {
  const { user, request } = useAuth();
  const [params] = useSearchParams();
  const client = useQueryClient();
  const queryKey = ["personal-waitlists", user?.id];
  const query = useQuery({ queryKey, queryFn: ({ signal }) => listWaitlists(request, signal) });
  const [pending, setPending] = useState<string | null>(null);
  const pendingRef = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState<unknown>(null);
  const resourceParam = params.get("resourceId") ?? "";
  const resourceId = /^[1-9]\d*$/.test(resourceParam) ? Number(resourceParam) : NaN;
  const selected = Number.isSafeInteger(resourceId) && resourceId > 0;
  const resourceName = params.get("name")?.trim() || `Resource ${resourceParam}`;

  async function change(action: string, operation: () => Promise<WaitlistEntry>) {
    if (pendingRef.current) return;
    pendingRef.current = true;
    setPending(action);
    setNotice("");
    setFailure(null);
    try {
      const entry = await operation();
      if (!mounted.current) return;
      // Cancel older reads before applying a confirmed mutation result.
      await client.cancelQueries({ queryKey });
      client.setQueryData<PersonalWaitlists>(queryKey, old => ({ items: [
        ...(old?.items ?? []).filter(item => item.id !== entry.id),
        ...(entry.status === "CANCELLED" ? [] : [entry]),
      ] }));
      setNotice(entry.status === "CANCELLED" ? "You left the waitlist." : "You joined the waitlist. This is not a reservation.");
      await client.invalidateQueries({ queryKey });
    } catch (error) {
      if (!mounted.current || (error instanceof DOMException && error.name === "AbortError")) return;
      setFailure(error);
      // Reconcile duplicates and entries changed since the last read.
      if (error instanceof ApiError && [404, 409].includes(error.status)) await client.invalidateQueries({ queryKey });
    } finally {
      pendingRef.current = false;
      if (mounted.current) setPending(null);
    }
  }

  return <section className="page-container space-y-6 min-w-0 [overflow-wrap:anywhere]" aria-labelledby="waitlists-title">
    <header className="page-heading">
      <h1 id="waitlists-title">My Waitlists</h1>
      <p>Your active entries and positions for each exact resource and time interval.</p>
    </header>
    <p role="status" aria-live="polite">{notice}</p>
    {failure !== null && <div role="alert" className="error-alert">
      <p>{errorMessage(failure)}</p>
      {failure instanceof ApiError && failure.code === "RESOURCE_ALREADY_AVAILABLE" && selected &&
        <Link to={`/reserve?${new URLSearchParams({ resourceId: String(resourceId), name: resourceName })}`}>Book the available time</Link>}
    </div>}
    {selected ? <JoinWaitlistForm key={`${resourceParam}:${params.get("desiredStart")}:${params.get("desiredEnd")}`}
      resourceId={resourceId} resourceName={resourceName}
      initialStart={params.get("desiredStart") ?? undefined} initialEnd={params.get("desiredEnd") ?? undefined}
      entries={query.data?.items ?? []} busy={pending !== null}
      onJoin={(input: JoinWaitlistInput) => change("join", () => joinWaitlist(request, input))} /> :
      <div className="welcome-card"><p>{resourceParam ? "Choose a valid resource from the catalog to join a waitlist." : "Choose a resource to join its waitlist."}</p>
        <Link to="/resources">Browse catalog</Link></div>}
    <div className="flex flex-wrap items-center justify-between gap-4">
      <h2>Active entries</h2>
      <button type="button" className="button secondary-button" disabled={query.isFetching || pending !== null}
        onClick={() => void query.refetch()}>Refresh positions</button>
    </div>
    {query.isFetching && <p role="status">{query.data ? "Updating waitlists..." : "Loading waitlists..."}</p>}
    {query.isError && <div role="alert" className="error-alert">
      <p>{query.data ? "Entries and positions below may be out of date. " : "Could not load your waitlists. "}{errorMessage(query.error)}</p>
      <button className="button secondary-button" type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>Retry loading waitlists</button>
    </div>}
    {query.isSuccess && query.data.items.length === 0 && <p className="empty-state">No active waitlist entries.</p>}
    {query.data && query.data.items.length > 0 && <>
      <p className="muted">Times are in your local timezone. Positions can change; refresh to see the latest.</p>
      <ul className="space-y-4" aria-label="Your waitlists">
        {query.data.items.map(entry => <li key={entry.id} className="welcome-card space-y-3">
          <h3 className="text-lg font-semibold"><Link to={`/resources/${encodeURIComponent(entry.resourceId)}`}>Resource {entry.resourceId}</Link></h3>
          <p><time dateTime={entry.desiredStart}>{formatTimeRange(entry.desiredStart, entry.desiredEnd)}</time></p>
          <p>{entry.status === "OFFERED" ? "Offered" : "Waiting"} · {entry.position === null ? "Position unavailable" : `Position ${entry.position}`}</p>
          <button className="button secondary-button" type="button" disabled={pending !== null}
            aria-label={`Leave waitlist for resource ${entry.resourceId}, entry ${entry.id}`}
            onClick={() => void change(entry.id, () => leaveWaitlist(request, entry.id))}>
            {pending === entry.id ? "Leaving..." : "Leave waitlist"}
          </button>
        </li>)}
      </ul>
    </>}
  </section>;
}
