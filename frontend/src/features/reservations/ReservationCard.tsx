import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "../auth/context";
import { cancelReservation, type PersonalReservation, type PersonalReservationsResponse } from "./api";
import { canCancelReservation } from "./eligibility";
import { formatTimeRange } from "./format";

const statusDisplay: Record<string, { label: string; className: string }> = {
  CONFIRMED: { label: "Confirmed", className: "border-success text-success" },
  AWAITING_CHECKIN: { label: "Awaiting check-in", className: "border-warning-container bg-warning-container text-primary" },
  ACTIVE: { label: "Checked in", className: "border-info text-info" },
  NO_SHOW: { label: "No-show", className: "border-error text-error" },
  COMPLETED: { label: "Completed", className: "border-on-surface text-on-surface" },
  CANCELLED: { label: "Cancelled", className: "border-on-surface text-on-surface" },
  EXPIRED: { label: "Expired", className: "border-on-surface text-on-surface" },
};

export function ReservationCard({ reservation }: { reservation: PersonalReservation }) {
  const { user, request } = useAuth();
  const client = useQueryClient();
  const [now, setNow] = useState(Date.now);
  const submitting = useRef(false);
  const cancellation = useMutation({
    mutationFn: () => cancelReservation(request, reservation.id),
    onMutate: () => client.cancelQueries({ queryKey: ["personal-reservations", user?.id] }),
    onSuccess: async (result) => {
      const queryKey = ["personal-reservations", user?.id];
      await client.cancelQueries({ queryKey });
      client.setQueryData<PersonalReservationsResponse>(queryKey, (previous) => previous ? {
        ...previous,
        items: previous.items.map((item) => item.id === result.id ? { ...item, status: result.status } : item),
      } : previous);
    },
  });

  useEffect(() => {
    const remaining = Date.parse(reservation.startTime) - Date.now();
    if (reservation.status !== "CONFIRMED" || !Number.isFinite(remaining) || remaining <= 0) return;
    const timer = window.setTimeout(() => setNow(Date.now()), Math.min(remaining, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [reservation.startTime, reservation.status, now]);

  async function handleCancel() {
    if (submitting.current || !canCancelReservation(reservation, Date.now())) return;
    submitting.current = true;
    try {
      await cancellation.mutateAsync();
    } catch {
      // The mutation error is displayed in the card below.
    } finally {
      submitting.current = false;
      setNow(Date.now());
    }
  }

  const resource = reservation.resource;
  const status = statusDisplay[reservation.status] ?? {
    label: "Status unavailable",
    className: "border-on-surface text-on-surface",
  };

  return (
    <article className="min-w-0 break-words rounded-lg border border-on-surface/20 bg-surface p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h2 className="min-w-0 text-lg font-semibold text-primary">
          {resource?.name ?? `Resource ${reservation.resourceId}`}
        </h2>
        <span className={`status-chip ${status.className}`}>{status.label}</span>
      </div>
      {resource ? (
        <p className="mt-2 text-sm text-on-surface/70">
          {resource.kind === "ROOM" ? "Room" : "Equipment"} · {resource.location}
        </p>
      ) : (
        <p className="mt-2 text-sm text-on-surface/70">Resource details are unavailable.</p>
      )}
      <dl className="mt-4 space-y-1 text-sm">
        <dt className="font-semibold text-primary">Reserved time</dt>
        <dd>
          <time dateTime={reservation.startTime}>
            {formatTimeRange(reservation.startTime, reservation.endTime)}
          </time>
        </dd>
      </dl>
      {canCancelReservation(reservation, now) && (
        <button
          type="button"
          className="mt-4 inline-flex min-h-11 max-w-full items-center justify-center rounded-md border border-error bg-surface px-5 py-2.5 font-semibold text-error transition duration-150 ease-out hover:bg-error hover:text-on-error active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60"
          disabled={cancellation.isPending}
          aria-label={`Cancel reservation for ${resource?.name ?? `Resource ${reservation.resourceId}`}`}
          onClick={() => void handleCancel()}
        >
          {cancellation.isPending ? "Cancelling..." : "Cancel reservation"}
        </button>
      )}
      {cancellation.isError && (
        <p role="alert" className="mt-4 rounded-md border border-error bg-error-container p-4 text-primary">
          Cancellation failed. {cancellation.error.message}
        </p>
      )}
    </article>
  );
}
