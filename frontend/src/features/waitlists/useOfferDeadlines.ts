import { useEffect, useRef, useState } from "react";
import type { PendingOffer, WaitlistEntry } from "./api";

export function useOfferDeadlines(entries: WaitlistEntry[], offers?: PendingOffer[]) {
  const lastSeen = useRef(new Map<string, PendingOffer>());
  const [, redraw] = useState(0);
  const currentOffers = new Map(offers?.map(offer => [offer.waitlistEntryId, offer]));
  const expiredOffers = new Map<string, PendingOffer>();
  const now = Date.now();
  let nextDeadline = Infinity;

  for (const entry of entries) {
    if (entry.status !== "OFFERED") continue;
    // A refresh may stop returning the offer before Waitlist removes the row.
    // Only current offers can be acted on. Remembered data can show expiry.
    const offer = currentOffers.get(entry.id) ?? lastSeen.current.get(entry.id);
    if (!offer) continue;
    const deadline = Date.parse(offer.expiresAt);
    if (deadline <= now) expiredOffers.set(entry.id, offer);
    else if (deadline < nextDeadline) nextDeadline = deadline;
  }

  useEffect(() => {
    for (const offer of offers ?? []) lastSeen.current.set(offer.waitlistEntryId, offer);
  }, [offers]);

  useEffect(() => {
    if (!Number.isFinite(nextDeadline)) return;
    let timer: number;
    function schedule() {
      const remaining = nextDeadline - Date.now();
      if (remaining <= 0) redraw(value => value + 1);
      else timer = window.setTimeout(schedule, Math.min(remaining, 2_147_483_647));
    }
    schedule();
    return () => window.clearTimeout(timer);
  }, [nextDeadline]);

  return { currentOffers, expiredOffers };
}
