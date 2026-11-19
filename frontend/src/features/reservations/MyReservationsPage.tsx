import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth/context";
import { getPersonalReservations } from "./api";
import { ReservationCard } from "./ReservationCard";

export function MyReservationsPage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const reservationId = params.get("reservationId");
  // A different account or booking link must load fresh owned booking details.
  return user ? <ReservationsSession key={JSON.stringify([user.id, reservationId])} reservationId={reservationId} /> : null;
}

function ReservationsSession({ reservationId }: { reservationId: string | null }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { staleTime: 0, retry: false } },
  }));
  useEffect(() => () => client.clear(), [client]);

  return (
    <QueryClientProvider client={client}>
      <ReservationsContent reservationId={reservationId} />
    </QueryClientProvider>
  );
}

function ReservationsContent({ reservationId }: { reservationId: string | null }) {
  const { user, request } = useAuth();
  const query = useQuery({
    queryKey: ["personal-reservations", user?.id],
    queryFn: ({ signal }) => getPersonalReservations(request, signal),
  });
  const reservations = query.data?.items.filter(item => reservationId === null || item.id === reservationId) ?? [];

  return (
    <section className="page-container min-w-0 [overflow-wrap:anywhere]" aria-labelledby="my-reservations-title" aria-busy={query.isFetching}>
      <header className="page-heading">
        <h1 id="my-reservations-title">{reservationId === null ? "My Reservations" : "Booking details"}</h1>
        <p>{reservationId === null ? "View your room and equipment reservations." : "Current details for your booking."}</p>
      </header>
      {reservationId !== null && <p className="mb-4 flex flex-wrap gap-4">
        <Link to="/notifications">Back to notifications</Link>
        <Link to="/my-reservations">View all reservations</Link>
      </p>}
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
      {query.isSuccess && reservationId !== null && reservations.length === 0 && (
        <div className="empty-state"><h2>This booking is no longer available.</h2>
          <p className="mt-2">It may no longer exist or may not be available to this account.</p>
        </div>
      )}
      {query.isSuccess && reservationId === null && reservations.length === 0 && (
        <div className="empty-state">
          <h2 className="text-lg font-semibold text-primary">No reservations yet.</h2>
          <p className="mt-2">Find something to reserve in the catalog.</p>
          <Link to="/resources" className="mt-4 inline-block">Browse catalog</Link>
        </div>
      )}
      {query.data && reservations.length > 0 && (
        <>
          <p className="mb-4 text-sm text-on-surface/70">Times are in your local timezone.</p>
          <ul className="space-y-4" aria-label="Your reservations">
            {reservations.map((reservation) => (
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
