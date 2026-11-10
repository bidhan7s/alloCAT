"""Background processing for overdue reservations."""

from collections.abc import Callable
import logging
import time
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.modules.reservations.no_show import mark_no_show
from app.modules.reservations.overdue import find_overdue_checkins

SessionFactory = Callable[[], Session]
logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def run_no_show_pass(as_of: datetime, session_factory: SessionFactory) -> int:
    """Mark overdue reservations as no-show and return the number changed."""
    with session_factory() as session:
        reservation_ids = [
            reservation.id for reservation in find_overdue_checkins(session, as_of)
        ]

    changed = 0
    for reservation_id in reservation_ids:
        try:
            with session_factory() as session:
                if mark_no_show(session, reservation_id, as_of):
                    changed += 1
        except Exception:
            logger.exception(
                "Failed to process no-show reservation %s",
                reservation_id,
            )

    return changed


def run_no_show_loop(
    session_factory: SessionFactory,
    *,
    clock: Callable[[], datetime] = _utc_now,
    monotonic_clock: Callable[[], float] = time.monotonic,
    wait: Callable[[float], None] = time.sleep,
    interval_seconds: float = 30.0,
) -> None:
    """Run no-show passes immediately and repeatedly without overlapping them."""
    while True:
        pass_started_at = monotonic_clock()
        try:
            run_no_show_pass(clock(), session_factory)
        except Exception:
            logger.exception(
                "No-show pass failed; retrying on the next poll"
            )

        elapsed_seconds = monotonic_clock() - pass_started_at
        wait(max(0.0, interval_seconds - elapsed_seconds))


def main() -> None:
    settings = get_settings()
    if settings.backend_internal_token is None or settings.waitlist_internal_token is None:
        raise RuntimeError("BACKEND_INTERNAL_TOKEN and WAITLIST_INTERNAL_TOKEN are required for startup")
    run_no_show_loop(SessionLocal)


if __name__ == "__main__":
    main()
