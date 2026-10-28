import { apiFetch, type ApiRequest } from "../../api";

export interface ReservationResource {
  id: string;
  name: string;
  kind: "ROOM" | "EQUIPMENT";
  location: string;
}

export interface PersonalReservation {
  id: string;
  resourceId: string;
  resource: ReservationResource | null;
  startTime: string;
  endTime: string;
  status: string;
}

export interface PersonalReservationsResponse {
  items: PersonalReservation[];
}

export interface ReservationCancelled {
  id: string;
  status: "CANCELLED";
  cancelledAt: string;
  releasedAt: string;
}

export interface ReservationCheckedIn {
  id: string;
  status: "ACTIVE" | "COMPLETED" | "EXPIRED";
  checkedInAt: string;
}

export function checkInReservation(
  request: ApiRequest,
  reservationId: string,
  qrPayload: string,
): Promise<ReservationCheckedIn> {
  return request<ReservationCheckedIn>(
    `/v1/reservations/${encodeURIComponent(reservationId)}/check-in`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ qrPayload }),
    },
  );
}

export function cancelReservation(
  request: ApiRequest,
  reservationId: string,
): Promise<ReservationCancelled> {
  return request<ReservationCancelled>(
    `/v1/reservations/${encodeURIComponent(reservationId)}/cancel`,
    { method: "POST" },
  );
}

export function getPersonalReservations(
  request: ApiRequest,
  signal: AbortSignal,
): Promise<PersonalReservationsResponse> {
  return request<PersonalReservationsResponse>("/v1/reservations", { signal });
}

export interface ReservationCreated {
  id: string;
  userId: string;
  resourceId: string;
  startTime: string;
  endTime: string;
  status: string;
  createdAt: string;
}

export interface CreateReservationInput {
  resourceId: number;
  startTime: string;
  endTime: string;
}

export function createReservation(input: CreateReservationInput): Promise<ReservationCreated> {
  return apiFetch<ReservationCreated>("/v1/reservations", { method: "POST", body: input });
}
