import type { ApiRequest } from "../../api";

export interface WaitlistEntry {
  id: string;
  resourceId: string;
  desiredStart: string;
  desiredEnd: string;
  status: "WAITING" | "OFFERED" | "CANCELLED";
  createdAt: string;
  position: number | null;
}

export interface PersonalWaitlists {
  items: WaitlistEntry[];
}

export interface JoinWaitlistInput {
  resourceId: number;
  desiredStart: string;
  desiredEnd: string;
}

export const listWaitlists = (request: ApiRequest, signal: AbortSignal) =>
  request<PersonalWaitlists>("/v1/waitlists", { signal });

export const joinWaitlist = (request: ApiRequest, input: JoinWaitlistInput) =>
  request<WaitlistEntry>("/v1/waitlists", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });

export const leaveWaitlist = (request: ApiRequest, id: string) =>
  request<WaitlistEntry>(`/v1/waitlists/${encodeURIComponent(id)}`, { method: "DELETE" });

export function waitlistLink(resourceId: string, name?: string, desiredStart?: string, desiredEnd?: string) {
  const params = new URLSearchParams({ resourceId });
  if (name) params.set("name", name);
  if (desiredStart) params.set("desiredStart", desiredStart);
  if (desiredEnd) params.set("desiredEnd", desiredEnd);
  return `/my-waitlists?${params}`;
}
