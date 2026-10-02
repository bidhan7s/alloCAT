import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../auth/context";

function BrowseSession() {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { staleTime: 30_000, retry: false } },
  }));
  useEffect(() => () => client.clear(), [client]);
  return <QueryClientProvider client={client}><Outlet /></QueryClientProvider>;
}

export function BrowseLayout() {
  const { user } = useAuth();
  // Signing out unmounts this provider; no cache survives into a later session.
  return user ? <BrowseSession key={user.id} /> : <Navigate to="/login" replace />;
}
