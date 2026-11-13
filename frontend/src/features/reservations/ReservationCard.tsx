import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/context";
import { cancelReservation, type PersonalReservation, type PersonalReservationsResponse } from "./api";
import { canCancelReservation, canCheckInReservation } from "./eligibility";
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
  const dialog = useRef<HTMLDialogElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const keepButton = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const dialogId = useId();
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
    onSettled: () => client.invalidateQueries({ queryKey: ["personal-reservations", user?.id] }),
  });

  useEffect(() => {
    if (reservation.status !== "CONFIRMED") return;
    const currentTime = Date.now();
    const boundaries = [Date.parse(reservation.startTime), Date.parse(reservation.checkinDeadline ?? "")];
    const nextBoundary = Math.min(...boundaries.filter((time) => time > currentTime));
    const remaining = nextBoundary - currentTime;
    if (!Number.isFinite(remaining)) return;
    const timer = window.setTimeout(() => setNow(Date.now()), Math.min(remaining, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [reservation.startTime, reservation.checkinDeadline, reservation.status, now]);

  useEffect(() => {
    if (!canCancelReservation(reservation, now) && !submitting.current && dialog.current?.open) {
      dialog.current.close();
    }
  }, [reservation, now]);

  function openCancellationDialog() {
    const currentTime = Date.now();
    setNow(currentTime);
    if (submitting.current || !canCancelReservation(reservation, currentTime) || dialog.current?.open) return;
    cancellation.reset();
    dialog.current?.showModal();
    keepButton.current?.focus();
  }

  function restoreFocus() {
    if (cancelButton.current && !cancelButton.current.disabled) cancelButton.current.focus();
    else heading.current?.focus();
  }

  async function handleCancel() {
    if (submitting.current || !dialog.current?.open) return;
    if (!canCancelReservation(reservation, Date.now())) {
      setNow(Date.now());
      dialog.current.close();
      return;
    }
    submitting.current = true;
    try {
      await cancellation.mutateAsync();
    } catch {
      // The mutation error is displayed in the card below.
    } finally {
      submitting.current = false;
      setNow(Date.now());
      if (dialog.current?.open) dialog.current.close();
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
        <h2 ref={heading} tabIndex={-1} className="min-w-0 text-lg font-semibold text-primary">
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
      {canCheckInReservation(reservation, now) && (
        <Link
          to={`/check-in?reservationId=${encodeURIComponent(reservation.id)}`}
          className="button primary-button mt-4 inline-flex"
        >
          Check in
        </Link>
      )}
      {canCancelReservation(reservation, now) && (
        <button
          ref={cancelButton}
          type="button"
          className="mt-4 inline-flex min-h-11 max-w-full items-center justify-center rounded-md border border-error bg-surface px-5 py-2.5 font-semibold text-error transition duration-150 ease-out hover:bg-error hover:text-on-error active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60"
          disabled={cancellation.isPending}
          aria-label={`Cancel reservation for ${resource?.name ?? `Resource ${reservation.resourceId}`}`}
          onClick={openCancellationDialog}
        >
          {cancellation.isPending ? "Cancelling..." : "Cancel reservation"}
        </button>
      )}
      <dialog
        ref={dialog}
        aria-labelledby={`${dialogId}-title`}
        aria-describedby={`${dialogId}-description`}
        onCancel={(event) => {
          if (submitting.current) event.preventDefault();
        }}
        onClose={restoreFocus}
        className="m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-lg overflow-y-auto break-words rounded-lg border border-on-surface/20 bg-surface p-6 text-on-surface shadow-sm backdrop:bg-primary/40"
      >
        <h2 id={`${dialogId}-title`}>Cancel this reservation?</h2>
        <p id={`${dialogId}-description`} className="mt-2">
          Cancelling your reservation for {resource?.name ?? `Resource ${reservation.resourceId}`} will release the reserved time so someone else can reserve it.
        </p>
        <p className="mt-4 text-sm">{formatTimeRange(reservation.startTime, reservation.endTime)}</p>
        <div className="mt-6 flex flex-wrap justify-end gap-3">
          <button
            ref={keepButton}
            type="button"
            className="button secondary-button"
            disabled={cancellation.isPending}
            onClick={() => dialog.current?.close()}
          >
            Keep reservation
          </button>
          <button
            type="button"
            className="button bg-error text-on-error hover:bg-primary"
            disabled={cancellation.isPending || !canCancelReservation(reservation, now)}
            onClick={() => void handleCancel()}
          >
            {cancellation.isPending ? "Cancelling..." : "Cancel reservation"}
          </button>
        </div>
      </dialog>
      <p
        role="status"
        aria-atomic="true"
        className={cancellation.isSuccess ? "mt-4 border-t-4 border-success pt-4 text-success" : "sr-only"}
      >
        {cancellation.isSuccess ? "Reservation cancelled. The reserved time has been released." : ""}
      </p>
      {cancellation.isError && reservation.status !== "CANCELLED" && (
        <p role="alert" className="mt-4 rounded-md border border-error bg-error-container p-4 text-primary">
          We couldn't confirm cancellation. {cancellation.error.message}
        </p>
      )}
    </article>
  );
}
