// SCRUM-58 uses the resource-creation contract; /availability remains unchanged.
export interface BrowseResource {
  id: string;
  name: string;
  kind: "ROOM" | "EQUIPMENT";
  category: string;
  equipmentType: string | null;
  capacity: number | null;
  features: string[];
  location: string;
  status: "ACTIVE" | "DISABLED" | "MAINTENANCE" | "RETIRED";
  createdAt: string;
  updatedAt: string;
}

export interface BrowseItem extends BrowseResource {
  isAvailable: boolean | null;
  nextAvailableTime: string | null;
}

export interface BrowseResponse {
  items: BrowseItem[];
  filters: {
    category: string | null;
    minCapacity: number | null;
    features: string[];
    equipmentType: string | null;
    startTime: string | null;
    endTime: string | null;
    availableOnly: boolean | null;
  };
  pagination: { page: number; pageSize: number; totalItems: number; totalPages: number };
}
