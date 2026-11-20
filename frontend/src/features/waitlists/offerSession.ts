import { createContext, useContext } from "react";

export const WaitlistOfferContext = createContext<{
  resolved: ReadonlySet<string>;
  resolveEntry: (entryId: string) => void;
} | null>(null);

export function useWaitlistOfferSession() {
  const session = useContext(WaitlistOfferContext);
  if (!session) throw new Error("WaitlistOfferSession is required.");
  return session;
}
