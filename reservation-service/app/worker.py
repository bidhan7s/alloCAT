"""One-pass background processing for overdue reservations."""

from collections.abc import Callable
from datetime import datetime
import logging

from sqlalchemy.orm import Session

from app.modules.reservations.no_show import mark_no_show
from app.modules.reservations.overdue import find_overdue_checkins

SessionFactory = Callable[[], Session]
logger = logging.getLogger(__name__)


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
