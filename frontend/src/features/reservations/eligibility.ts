import type { PersonalReservation } from "./api";

export function canCancelReservation(reservation: PersonalReservation, now: number): boolean {
  return reservation.status === "CONFIRMED" && Date.parse(reservation.startTime) > now;
}

export function canCheckInReservation(reservation: PersonalReservation, now: number): boolean {
  return reservation.status === "CONFIRMED"
    && reservation.resource?.kind === "ROOM"
    && reservation.checkinDeadline !== null
    && Date.parse(reservation.startTime) <= now
    && now < Date.parse(reservation.checkinDeadline);
}
