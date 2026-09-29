export interface Resource {
  id: string;
  name: string;
  category: string;
  capacity: number | null;
  features: string[];
  location: string;
  status: string;
  isAvailable: boolean | null;
  nextAvailableTime: string | null;
}

export interface ResourceSearchFilters {
  category: string;
  minCapacity: string;
  features: string[];
  startTime: string;
  endTime: string;
}

export interface AppliedResourceFilters {
  category: string | null;
  minCapacity: number | null;
  features: string[];
  startTime: string | null;
  endTime: string | null;
  availableOnly: boolean | null;
}

export interface ResourceSearchResponse {
  items: Resource[];
  filters: AppliedResourceFilters;
  pagination: {
    page: number;
    pageSize: number;
    totalItems: number;
    totalPages: number;
  };
}
