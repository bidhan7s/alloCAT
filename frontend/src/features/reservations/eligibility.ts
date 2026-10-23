import type { PersonalReservation } from "./api";

export function canCancelReservation(reservation: PersonalReservation, now: number): boolean {
  return reservation.status === "CONFIRMED" && Date.parse(reservation.startTime) > now;
}
