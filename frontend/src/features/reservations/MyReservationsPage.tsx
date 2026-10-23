import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";

import { useAuth } from "../auth/context";
import { getPersonalReservations } from "./api";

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
    <section className="page-container" aria-labelledby="my-reservations-title" aria-busy={query.isFetching}>
      <header className="page-heading">
        <h1 id="my-reservations-title">My Reservations</h1>
        <p>View your room and equipment reservations.</p>
      </header>
    </section>
  );
}
