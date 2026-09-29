import { apiFetch } from "../../api";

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
