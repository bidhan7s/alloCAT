import type { PersonalReservation } from "./api";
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
    </article>
  );
}
