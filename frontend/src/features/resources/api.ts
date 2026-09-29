import { request as defaultRequest, type ApiRequest } from "../../api";
import type { ResourceSearchFilters, ResourceSearchResponse } from "./types";

interface SearchOptions {
  page?: number;
  signal?: AbortSignal;
  request?: ApiRequest;
}

export function searchResources(
  filters: ResourceSearchFilters,
  { page = 1, signal, request = defaultRequest }: SearchOptions = {},
): Promise<ResourceSearchResponse> {
  const query = new URLSearchParams({ page: String(page), pageSize: "20" });

  if (filters.category) query.set("category", filters.category);
  if (filters.minCapacity) query.set("minCapacity", filters.minCapacity);
  if (filters.features.length) query.set("features", filters.features.join(","));
  if (filters.startTime && filters.endTime) {
    query.set("startTime", new Date(filters.startTime).toISOString());
    query.set("endTime", new Date(filters.endTime).toISOString());
    query.set("availableOnly", "true");
  }

  return request<ResourceSearchResponse>(
    `/v1/resources/availability?${query.toString()}`,
    { signal },
  );
}
