"""One transaction-scoped account guard for direct bookings and offer claims."""

from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import Reservation
from app.modules.reservations.errors import reservation_error

MAXIMUM_ACCOUNT_RESERVATIONS = 2
COUNTED_RESERVATION_STATUSES = ("CONFIRMED", "ACTIVE")


def enforce_account_reservation_limit(db: Session, user_id: int) -> None:
    """Lock and check capacity before staging a new reservation.

    Call with the authenticated account ID, in the SAME READ COMMITTED
    transaction that will create the reservation and allocate/transfer its slot.
    The caller owns commit/rollback. Never commit between this check and the
    write. Offer claims must take this lock before locking the offer/allocation;
    replaying an already successful claim must return its stored result instead
    of checking capacity for a second reservation.

    Negative single-bigint advisory keys are reserved for account capacity.
    Mapping the positive bigint ID to its negative is collision-free, including
    accounts that have no reservation rows yet. Separate lock and count queries
    let the count see the previous holder's commit after waiting for the lock.
    """
    if type(user_id) is not int or not 0 < user_id <= 9223372036854775807:
        raise ValueError("A positive bigint account ID is required")
    connection = db.connection()
    if (connection.get_isolation_level() != "READ COMMITTED"
            or connection.connection.dbapi_connection.autocommit):
        raise RuntimeError("The account reservation guard requires READ COMMITTED without autocommit")

    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": -user_id})
    # Include earlier reservations staged in this transaction when autoflush
    # is disabled. The candidate being checked must not have been added yet.
    db.flush()
    now = datetime.now(UTC)
    count = db.scalar(
        select(func.count()).select_from(Reservation).where(
            Reservation.user_id == user_id,
            Reservation.status.in_(COUNTED_RESERVATION_STATUSES),
            Reservation.end_time > now,
        )
    )
    if count >= MAXIMUM_ACCOUNT_RESERVATIONS:
        raise reservation_error(
            409, "RESERVATION_LIMIT_REACHED",
            "You can have at most two ongoing or upcoming reservations. "
            "Cancel a reservation or wait for one to end before booking again.",
        )
