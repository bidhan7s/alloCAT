import { useState, type ReactNode } from "react";
import { WaitlistOfferContext } from "./offerSession";

export function WaitlistOfferSession({ children, userId }: { children: ReactNode; userId?: string }) {
  const [session, setSession] = useState(() => ({ userId, resolved: new Set<string>() }));
  const current = session.userId === userId ? session : { userId, resolved: new Set<string>() };
  if (current !== session) setSession(current);

  function resolveEntry(entryId: string) {
    setSession(previous => previous.userId !== userId || previous.resolved.has(entryId)
      ? previous : { userId, resolved: new Set([...previous.resolved, entryId]) });
  }

  return <WaitlistOfferContext.Provider value={{ resolved: current.resolved, resolveEntry }}>{children}</WaitlistOfferContext.Provider>;
}
