import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/context";
import { BrowseFilters } from "./BrowseFilters";
import { categoryLabel, featureLabel } from "./options";
import type { BrowseResponse } from "./browseTypes";

export function BrowseCatalogPage() {
  const { request } = useAuth();
  const [params, setParams] = useSearchParams();
  const search = params.toString();
  const query = useQuery({
    queryKey: ["resources", search],
    queryFn: ({ signal }) => request<BrowseResponse>(`/v1/resources${search ? `?${search}` : ""}`, { signal }),
    staleTime: params.has("startTime") ? 0 : 30_000,
  });
  // Hide stale data after a failed refresh so old availability is never presented as current.
  const data = query.isError ? undefined : query.data;
  const filtered = ["category", "minCapacity", "features", "equipmentType", "startTime", "endTime"].some(key => params.has(key));
  function goToPage(page: number) {
    const next = new URLSearchParams(params); next.set("page", String(page)); setParams(next);
  }
  return <div className="page-container">
    <header className="page-heading"><h1>Catalog</h1><p>Browse campus rooms and equipment, then filter the catalog to match your needs.</p></header>
    <BrowseFilters key={search} params={params} apply={setParams} />
    <section className="results-section" aria-labelledby="browse-results-title" aria-busy={query.isFetching}>
      <div className="results-heading"><h2 id="browse-results-title">Resources</h2><p className="result-count" role="status">
        {data ? `${data.pagination.totalItems} ${data.pagination.totalItems === 1 ? "resource" : "resources"}` : query.isError ? "Resources unavailable" : "Loading resources..."}
      </p></div>
      {query.isPending && <div className="loading-state" aria-hidden="true">{[0, 1, 2].map(item => <div className="skeleton-card" key={item} />)}</div>}
      {query.isError && <div className="error-alert" role="alert"><p>Resources could not load. {query.error.message}</p>
        <button className="button secondary-button" onClick={() => void query.refetch()}>Retry</button></div>}
      {data && <>
        {data.items.length === 0 ? <div className="empty-state"><h2>{data.pagination.totalItems > 0 ? "No resources on this page." : filtered ? "No resources match your filters." : "No resources are listed yet."}</h2>
          {data.pagination.totalItems > 0 && <button className="button secondary-button" onClick={() => goToPage(1)}>Go to first page</button>}
          {filtered && <button className="button secondary-button" onClick={() => setParams(new URLSearchParams())}>Clear filters</button>}
        </div> : <ul className="resource-grid">{data.items.map(resource => {
          const detail = `${resource.id}${search ? `?${search}` : ""}`;
          return <li key={resource.id} className="resource-card">
            <div className="resource-card-heading"><h2><Link to={detail}>{resource.name}</Link></h2>
              <span className={`status-chip ${resource.isAvailable === false ? "error" : "success"}`}>{resource.isAvailable === null ? "In service" : resource.isAvailable ? "Available" : "Unavailable"}</span></div>
            <p className="resource-category">{resource.kind === "ROOM" ? "Room" : "Equipment"} · {categoryLabel(resource.category)}</p>
            <p className="resource-location">{resource.location}</p>
            {resource.kind === "ROOM" && <p className="resource-capacity">{resource.capacity} people</p>}
            <div className="feature-list" aria-label="Features">{resource.features.length ? resource.features.map(feature => <span key={feature}>{featureLabel(feature)}</span>) : <span>No features listed</span>}</div>
            {resource.isAvailable === null && <p className="muted mt-4">Select a time to check availability.</p>}
            <Link className="mt-4" to={detail} aria-label={`View details for ${resource.name}`}>View details →</Link>
          </li>;
        })}</ul>}
        {data.pagination.totalPages > 0 && <nav className="pagination" aria-label="Resource result pages">
          <button className="button secondary-button" disabled={data.pagination.page <= 1} onClick={() => goToPage(data.pagination.page - 1)}>Previous</button>
          <span>Page {data.pagination.page} of {data.pagination.totalPages}</span>
          <button className="button secondary-button" disabled={data.pagination.page >= data.pagination.totalPages} onClick={() => goToPage(data.pagination.page + 1)}>Next</button>
        </nav>}
      </>}
    </section>
  </div>;
}
