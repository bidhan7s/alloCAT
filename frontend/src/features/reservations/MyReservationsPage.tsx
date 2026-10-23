import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/context";
import { getPersonalReservations } from "./api";
import { ReservationCard } from "./ReservationCard";

export function MyReservationsPage() {
  const { user } = useAuth();
  return user ? <ReservationsSession key={user.id} /> : null;
}

function ReservationsSession() {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { staleTime: 0, retry: false } },
  }));
  useEffect(() => () => client.clear(), [client]);

  return (
    <QueryClientProvider client={client}>
      <ReservationsContent />
    </QueryClientProvider>
  );
}

function ReservationsContent() {
  const { user, request } = useAuth();
  const query = useQuery({
    queryKey: ["personal-reservations", user?.id],
    queryFn: ({ signal }) => getPersonalReservations(request, signal),
  });

  return (
    <section className="page-container min-w-0 [overflow-wrap:anywhere]" aria-labelledby="my-reservations-title" aria-busy={query.isFetching}>
      <header className="page-heading">
        <h1 id="my-reservations-title">My Reservations</h1>
        <p>View your room and equipment reservations.</p>
      </header>
      <p role="status" className="mb-4 text-sm text-on-surface/70">
        {query.isFetching
          ? query.data ? "Updating reservations..." : "Loading reservations..."
          : ""}
      </p>
      {query.isPending && (
        <div aria-hidden="true" className="space-y-4">
          {[0, 1, 2].map((item) => (
            <div key={item} className="h-40 animate-pulse rounded-lg bg-on-surface/10 motion-reduce:animate-none" />
          ))}
        </div>
      )}
      {query.isError && (
        <div role="alert" className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-md border border-error bg-error-container p-4 text-primary">
          <p className="min-w-0 flex-1 basis-60">
            {query.data
              ? "We couldn't update your reservations. The information below may be out of date."
              : "We couldn't load your reservations."}
            {" "}{query.error.message}
          </p>
          <button
            type="button"
            className="button secondary-button"
            disabled={query.isFetching}
            onClick={() => void query.refetch()}
          >
            {query.isFetching ? "Retrying..." : "Retry"}
          </button>
        </div>
      )}
      {query.isSuccess && query.data.items.length === 0 && (
        <div className="empty-state">
          <h2 className="text-lg font-semibold text-primary">No reservations yet.</h2>
          <p className="mt-2">Find something to reserve in the catalog.</p>
          <Link to="/resources" className="mt-4 inline-block">Browse catalog</Link>
        </div>
      )}
      {query.data && query.data.items.length > 0 && (
        <>
          <p className="mb-4 text-sm text-on-surface/70">Times are in your local timezone.</p>
          <ul className="space-y-4" aria-label="Your reservations">
            {query.data.items.map((reservation) => (
              <li key={reservation.id}>
                <ReservationCard reservation={reservation} />
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
