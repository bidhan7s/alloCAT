import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/context";
import { categoryLabel, featureLabel } from "./options";
import type { BrowseResource } from "./browseTypes";
import { waitlistLink } from "../waitlists/api";
import { DownloadRoomQr } from "./DownloadRoomQr";

export function BrowseDetailPage() {
  const { resourceId = "" } = useParams();
  const [params] = useSearchParams();
  const { request, user } = useAuth();
  const validId = /^[1-9]\d{0,18}$/.test(resourceId) && BigInt(resourceId) <= 9223372036854775807n;
  const query = useQuery({
    queryKey: ["resource", resourceId],
    queryFn: ({ signal }) => request<BrowseResource>(`/v1/resources/${resourceId}`, { signal }),
    enabled: validId,
  });
  const resource = query.data;
  const missing = !validId || (query.error instanceof ApiError && query.error.status === 404);
  const bookable = resource?.status === "ACTIVE" && Number.isSafeInteger(Number(resource.id));
  const back = `/resources${params.size ? `?${params}` : ""}`;
  return <section className="page-container space-y-6">
    <Link to={back}>← Back to Resources</Link>
    {missing ? <div className="empty-state"><h1>Resource not found.</h1></div> : query.isPending ? <div role="status"><p>Loading resource...</p><div className="loading-placeholder" aria-hidden="true"><span /><span /><span /></div></div> : query.isError ?
      <div className="error-alert" role="alert"><h1>Resource could not load.</h1><p>{query.error.message}</p>
        <button className="button secondary-button" onClick={() => void query.refetch()}>Retry</button></div> : resource &&
      <article className="rounded-lg border border-on-surface/20 bg-surface p-6 shadow-sm">
        <header className="page-heading"><h1>{resource.name}</h1><p>{resource.kind === "ROOM" ? "Room" : "Equipment"} · {categoryLabel(resource.category)}</p></header>
        <dl>
          <div><dt>Location</dt><dd>{resource.location}</dd></div>
          {resource.kind === "ROOM" && <div><dt>Capacity</dt><dd>{resource.capacity} people</dd></div>}
          {resource.kind === "EQUIPMENT" && <div><dt>Equipment type</dt><dd>{resource.equipmentType}</dd></div>}
          <div><dt>Features</dt><dd>{resource.features.length ? resource.features.map(featureLabel).join(" · ") : "No features listed."}</dd></div>
          <div><dt>Status</dt><dd>{resource.status.charAt(0) + resource.status.slice(1).toLowerCase()}</dd></div>
        </dl>
        {user?.role === "administrator" && resource.kind === "ROOM" &&
          <DownloadRoomQr key={resource.id} roomId={resource.id} />}
        <Link to={`/resources?${new URLSearchParams({ category: resource.category })}`}>Browse all {categoryLabel(resource.category)}</Link>
        <div className="mt-6 space-y-3 border-t border-on-surface/20 pt-6"><h2>Reserve this resource</h2>
          {bookable ? <><p>Select a date and time on the reservation page. Availability is checked when you book.</p>
            <Link className="button secondary-button" to={`/reserve?${new URLSearchParams({ resourceId: resource.id, name: resource.name })}`}>{resource.kind === "ROOM" ? "Reserve Room" : "Reserve Equipment"}</Link></> :
            <><p>Booking is currently unavailable for this resource.</p><button className="button secondary-button" disabled>{resource.kind === "ROOM" ? "Reserve Room" : "Reserve Equipment"}</button></>}
        </div>
        {bookable && user?.role === "student" && <div className="mt-6 space-y-3 border-t border-on-surface/20 pt-6">
          <h2>Need a time that is already taken?</h2>
          <p>Join the waitlist for your requested time. Joining does not reserve this resource.</p>
          <Link className="button secondary-button" to={waitlistLink(resource.id, resource.name, params.get("startTime") ?? undefined, params.get("endTime") ?? undefined)}>Join waitlist</Link>
        </div>}
      </article>}
  </section>;
}
