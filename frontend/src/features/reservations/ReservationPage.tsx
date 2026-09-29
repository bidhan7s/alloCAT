import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useAccessToken } from "../../lib/session";
import { ReservationForm } from "./ReservationForm";
import type { ReservationCreated } from "./api";
import { formatTimeRange } from "./format";

const confirmedChipClass =
  "inline-flex items-center rounded-full border border-success bg-surface px-2 py-0.5 text-sm font-semibold text-success";

const secondaryButtonClass =
  "inline-flex items-center justify-center rounded-md border border-primary bg-surface px-5 py-2.5 font-semibold text-primary transition duration-150 ease-out hover:bg-background active:scale-[0.97]";

function parseResourceId(raw: string | null): number | null {
  if (raw === null || !/^\d+$/.test(raw)) return null;
  const value = Number(raw);
  return Number.isSafeInteger(value) && value > 0 ? value : null;
}

export function ReservationPage() {
  const [searchParams] = useSearchParams();
  const resourceId = parseResourceId(searchParams.get("resourceId"));
  const resourceName = searchParams.get("name")?.trim() || undefined;
  const token = useAccessToken();

  const displayName = resourceName ?? `Resource ${resourceId ?? ""}`.trim();

  if (resourceId === null) {
    return (
      <section className="mx-auto max-w-prose rounded-lg border border-on-surface/20 bg-surface p-6 shadow-sm">
        <h1 className="text-2xl font-bold text-primary sm:text-3xl">Reserve a resource</h1>
        <p className="mt-2 text-base text-on-surface/70">
          We couldn't find that resource. Choose a resource from the catalog, then select
          Reserve.
        </p>
      </section>
    );
  }

  if (token === null) {
    return (
      <div className="space-y-6">
        <h1 className="break-words text-2xl font-bold text-primary sm:text-3xl">Reserve {displayName}</h1>
        <div className="rounded-md border border-info bg-info-container p-4 text-primary">
          <p className="text-base">
            Please <Link className="font-semibold underline" to="/login">sign in</Link> to continue.
          </p>
        </div>
      </div>
    );
  }

  return <SelectedReservation key={`${resourceId}:${token ? "authed" : "anon"}`} resourceId={resourceId} resourceName={resourceName} />;
}

function SelectedReservation({ resourceId, resourceName }: { resourceId: number; resourceName?: string }) {
  const [created, setCreated] = useState<ReservationCreated | null>(null);
  const [repeat, setRepeat] = useState(false);
  const displayName = resourceName ?? `Resource ${resourceId}`;

  return (
    <div className="space-y-6 break-words">
      <div>
        <h1 className="text-2xl font-bold text-primary sm:text-3xl">Reserve {displayName}</h1>
        <p className="mt-1 text-sm text-on-surface/70">
          Pick a date and a time range. Times are in your local timezone.
        </p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(18rem,1fr)]">
        <div className="min-w-0">
          {created !== null ? (
            <section
              aria-labelledby="reservation-confirmed"
              className="rounded-lg border border-on-surface/20 border-t-4 border-t-success bg-surface p-6 shadow-sm"
            >
              <h2
                id="reservation-confirmed"
                tabIndex={-1}
                ref={(node) => node?.focus()}
                className="text-lg font-semibold text-primary"
              >
                Reservation confirmed
              </h2>
              <p className="mt-2 max-w-prose text-base text-on-surface">
                Your reservation for <strong>{displayName}</strong> on{" "}
                <time dateTime={created.startTime}>
                  {formatTimeRange(created.startTime, created.endTime)}
                </time>{" "}
                is confirmed.
              </p>
              <dl className="mt-6 grid grid-cols-1 gap-y-2 text-sm sm:grid-cols-[8rem_minmax(0,1fr)]">
                <dt className="font-semibold text-primary">Resource</dt>
                <dd>{displayName}</dd>
                <dt className="font-semibold text-primary">Reserved time</dt>
                <dd>
                  <time dateTime={created.startTime}>
                    {formatTimeRange(created.startTime, created.endTime)}
                  </time>
                </dd>
                <dt className="font-semibold text-primary">Reservation ID</dt>
                <dd className="font-mono text-sm">{created.id}</dd>
                <dt className="font-semibold text-primary">Status</dt>
                <dd>
                  <span className={confirmedChipClass}>Confirmed</span>
                </dd>
              </dl>
              <div className="mt-6 rounded-md border border-primary/20 bg-warning-container p-4 text-base text-primary">
                <strong>Rooms:</strong> check in within 15 minutes of the start time or
                the reservation is released.
              </div>

              <div className="mt-6">
                <button
                  type="button"
                  className={secondaryButtonClass}
                  onClick={() => {
                    setRepeat(true);
                    setCreated(null);
                  }}
                >
                  Make another reservation
                </button>
              </div>
            </section>
          ) : (
            <ReservationForm
              resourceId={resourceId}
              resourceName={resourceName}
              onReserved={setCreated}
              focusOnMount={repeat}
            />
          )}
        </div>

        <aside className="rounded-lg border border-on-surface/20 bg-surface p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-primary">Good to know</h2>
          <ul className="mt-3 list-disc space-y-3 ps-5 text-base text-on-surface/70">
            <li>
              <strong className="text-primary">Rooms:</strong> check in within 15
              minutes of the start time or the reservation is released.
            </li>
            <li>
              <strong className="text-primary">Duration.</strong> Reservations run from 15
              minutes up to 2 hours.
            </li>
            <li>
              <strong className="text-primary">Plan ahead.</strong> You can reserve up to 7
              days in advance.
            </li>
            <li>
              <strong className="text-primary">One reservation per slot.</strong> Overlapping
              requests cannot both succeed. If your time is taken, choose another time.
            </li>
          </ul>
        </aside>
      </div>
    </div>
  );
}
