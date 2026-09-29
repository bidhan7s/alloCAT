import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, type ApiRequest } from "../../api";
import { searchResources } from "./api";
import { CATEGORY_OPTIONS, FEATURE_OPTIONS, categoryLabel, featureLabel } from "./options";
import { earliestStartValue, latestStartValue, validateTimeWindow } from "./time";
import type { Resource, ResourceSearchFilters, ResourceSearchResponse } from "./types";

const EMPTY_FILTERS: ResourceSearchFilters = {
  category: "",
  minCapacity: "",
  features: [],
  startTime: "",
  endTime: "",
};

interface ResourceCatalogProps {
  request?: ApiRequest;
}

export function ResourceCatalog({ request }: ResourceCatalogProps) {
  const [draft, setDraft] = useState<ResourceSearchFilters>(EMPTY_FILTERS);
  const [applied, setApplied] = useState<ResourceSearchFilters>(EMPTY_FILTERS);
  const [response, setResponse] = useState<ResourceSearchResponse | null>(null);
  const [page, setPage] = useState(1);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<{ message: string; signedOut: boolean } | null>(null);
  const [requestKey, setRequestKey] = useState(0);
  const [timeTouched, setTimeTouched] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [earliestStart] = useState(() => earliestStartValue());
  const [latestStart] = useState(() => latestStartValue());

  const timeError = validateTimeWindow(draft);
  const activeFilterCount = useMemo(() => {
    const filters = response?.filters;
    if (!filters) return 0;
    return Number(Boolean(filters.category))
      + Number(Boolean(filters.minCapacity))
      + filters.features.length
      + Number(Boolean(filters.startTime && filters.endTime));
  }, [response]);

  useEffect(() => {
    if (timeError || filtersEqual(draft, applied)) return;
    const timer = window.setTimeout(() => {
      setPage(1);
      setApplied({ ...draft, features: [...draft.features] });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [applied, draft, timeError]);

  useEffect(() => {
    const controller = new AbortController();
    setIsLoading(true);
    setError(null);

    searchResources(applied, { page, signal: controller.signal, request })
      .then((result) => {
        setResponse(result);
        setIsLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        setError({
          message: caught instanceof Error ? caught.message : "Something went wrong. Please try again.",
          signedOut: caught instanceof ApiError && caught.status === 401,
        });
        setIsLoading(false);
      });

    return () => controller.abort();
  }, [applied, page, request, requestKey]);

  const clearFilters = useCallback(() => {
    setDraft(EMPTY_FILTERS);
    setApplied(EMPTY_FILTERS);
    setPage(1);
    setTimeTouched(false);
  }, []);

  const toggleFeature = (feature: string) => {
    setDraft((current) => ({
      ...current,
      features: current.features.includes(feature)
        ? current.features.filter((item) => item !== feature)
        : [...current.features, feature],
    }));
  };

  const resultMessage = isLoading && !response
    ? "Loading resources..."
    : response
      ? `${response.pagination.totalItems} ${response.pagination.totalItems === 1 ? "resource" : "resources"}`
      : "Resources unavailable";

  return (
    <main id="main-content" className="page-container" tabIndex={-1}>
      <header className="page-heading">
        <h1>Catalog</h1>
        <p>Browse campus rooms and equipment, then filter the catalog to match your needs.</p>
      </header>

      <section className="filter-card" aria-labelledby="filters-heading">
        <div className="filter-card-heading">
          <div>
            <h2 id="filters-heading">Filters</h2>
            <p>Results update as you make selections.</p>
          </div>
          <button
            className="button secondary-button filter-toggle"
            type="button"
            aria-expanded={filtersOpen}
            aria-controls="filter-fields"
            onClick={() => setFiltersOpen((current) => !current)}
          >
            Filters{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}
          </button>
        </div>

        <div id="filter-fields" className={`filter-fields ${filtersOpen ? "open" : ""}`}>
          <fieldset className="filter-group">
            <legend>Category</legend>
            <label className="sr-only" htmlFor="category">Category</label>
            <select
              id="category"
              value={draft.category}
              onChange={(event) => setDraft((current) => ({ ...current, category: event.target.value }))}
            >
              <option value="">All categories</option>
              {CATEGORY_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </fieldset>

          <fieldset className="filter-group">
            <legend>Minimum capacity</legend>
            <p id="capacity-hint" className="field-hint">Rooms only. Equipment is excluded when set.</p>
            <label className="sr-only" htmlFor="capacity">Minimum capacity</label>
            <input
              id="capacity"
              type="number"
              inputMode="numeric"
              min="1"
              step="1"
              value={draft.minCapacity}
              aria-describedby="capacity-hint"
              onChange={(event) => setDraft((current) => ({ ...current, minCapacity: event.target.value }))}
            />
          </fieldset>

          <fieldset className="filter-group feature-group">
            <legend>Features</legend>
            <div className="feature-options">
              {FEATURE_OPTIONS.map((option) => (
                <label key={option.value} className="check-option">
                  <input
                    type="checkbox"
                    checked={draft.features.includes(option.value)}
                    onChange={() => toggleFeature(option.value)}
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className="filter-group time-group">
            <legend>Availability</legend>
            <p id="time-hint" className="field-hint">Times are in your local timezone.</p>
            <div className="time-fields">
              <div>
                <label htmlFor="start-time">Start</label>
                <input
                  id="start-time"
                  type="datetime-local"
                  min={earliestStart}
                  max={latestStart}
                  step="900"
                  value={draft.startTime}
                  aria-describedby={`time-hint${timeTouched && timeError ? " time-error" : ""}`}
                  aria-invalid={Boolean(timeTouched && timeError)}
                  onBlur={() => setTimeTouched(true)}
                  onChange={(event) => setDraft((current) => ({ ...current, startTime: event.target.value }))}
                />
              </div>
              <div>
                <label htmlFor="end-time">End</label>
                <input
                  id="end-time"
                  type="datetime-local"
                  min={draft.startTime || earliestStart}
                  step="900"
                  value={draft.endTime}
                  aria-describedby={`time-hint${timeTouched && timeError ? " time-error" : ""}`}
                  aria-invalid={Boolean(timeTouched && timeError)}
                  onBlur={() => setTimeTouched(true)}
                  onChange={(event) => setDraft((current) => ({ ...current, endTime: event.target.value }))}
                />
              </div>
            </div>
            <p id="time-error" className="field-error" aria-live="polite">
              {timeTouched ? timeError : ""}
            </p>
          </fieldset>

          <div className="filter-actions">
            <button className="button secondary-button" type="button" onClick={clearFilters}>
              Clear filters
            </button>
          </div>
        </div>
      </section>

      <section className="results-section" aria-labelledby="results-heading" aria-busy={isLoading}>
        <div className="results-heading">
          <h2 id="results-heading">Resources</h2>
          <p className="result-count" aria-live="polite" aria-atomic="true">{resultMessage}</p>
        </div>

        {error && (
          <ErrorAlert
            message={error.message}
            signedOut={error.signedOut}
            onRetry={() => setRequestKey((value) => value + 1)}
          />
        )}
        {isLoading && !response && <LoadingState />}
        {response && response.items.length === 0 && !isLoading && !error && (
          <EmptyState hasFilters={activeFilterCount > 0} onClear={clearFilters} />
        )}
        {response && response.items.length > 0 && (
          <>
            <ul className="resource-grid">
              {response.items.map((resource) => (
                <ResourceCard key={resource.id} resource={resource} />
              ))}
            </ul>
            {response.pagination.totalPages > 1 && (
              <nav className="pagination" aria-label="Resource result pages">
                <button
                  className="button secondary-button"
                  type="button"
                  onClick={() => setPage((value) => value - 1)}
                  disabled={page === 1}
                >
                  Previous
                </button>
                <span>Page {page} of {response.pagination.totalPages}</span>
                <button
                  className="button secondary-button"
                  type="button"
                  onClick={() => setPage((value) => value + 1)}
                  disabled={page === response.pagination.totalPages}
                >
                  Next
                </button>
              </nav>
            )}
          </>
        )}
      </section>
    </main>
  );
}

function ResourceCard({ resource }: { resource: Resource }) {
  const status = resource.isAvailable === null
    ? { label: "In service", className: "success" }
    : resource.isAvailable
      ? { label: "Available", className: "success" }
      : { label: "Unavailable", className: "error" };

  return (
    <li className="resource-card">
      <div className="resource-card-heading">
        <h2>{resource.name}</h2>
        <span className={`status-chip ${status.className}`}>{status.label}</span>
      </div>
      <p className="resource-category">{categoryLabel(resource.category)}</p>
      <p className="resource-location">{resource.location}</p>
      {resource.capacity !== null && <p className="resource-capacity">{resource.capacity} people</p>}
      <div className="feature-list" aria-label="Features">
        {resource.features.length > 0
          ? resource.features.map((feature) => <span key={feature}>{featureLabel(feature)}</span>)
          : <span>No features listed</span>}
      </div>
    </li>
  );
}

function LoadingState() {
  return (
    <div className="loading-state" role="status">
      <span className="sr-only">Loading resources...</span>
      {[0, 1, 2].map((item) => <div key={item} className="skeleton-card" aria-hidden="true" />)}
    </div>
  );
}

function ErrorAlert({
  message,
  signedOut,
  onRetry,
}: {
  message: string;
  signedOut: boolean;
  onRetry: () => void;
}) {
  return (
    <div className="error-alert" role="alert">
      <p>{message}</p>
      {!signedOut && (
        <button className="button secondary-button" type="button" onClick={onRetry}>Retry</button>
      )}
    </div>
  );
}

function EmptyState({ hasFilters, onClear }: { hasFilters: boolean; onClear: () => void }) {
  return (
    <div className="empty-state">
      <h2>{hasFilters ? "No resources match your filters." : "No resources are listed yet."}</h2>
      <p>{hasFilters ? "Try clearing a filter or two." : "Check back soon."}</p>
      {hasFilters && (
        <button className="button secondary-button" type="button" onClick={onClear}>Clear filters</button>
      )}
    </div>
  );
}

function filtersEqual(left: ResourceSearchFilters, right: ResourceSearchFilters): boolean {
  return left.category === right.category
    && left.minCapacity === right.minCapacity
    && left.startTime === right.startTime
    && left.endTime === right.endTime
    && left.features.length === right.features.length
    && left.features.every((feature, index) => feature === right.features[index]);
}
