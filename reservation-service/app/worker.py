"""Background processing for no-shows, offers, and recipient notifications."""

import logging
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.modules.notifications.processing import run_booking_notification_pass, run_offer_notification_pass
from app.modules.notifications.reminders import run_room_reminder_pass
from app.modules.reservations.claim_delivery import run_claim_delivery_pass
from app.modules.reservations.completion import complete_reservation, find_due_completions
from app.modules.reservations.no_show import mark_no_show
from app.modules.reservations.offer_cleanup import run_offer_cleanup_pass
from app.modules.reservations.offer_eligibility import has_offer_capacity
from app.modules.reservations.overdue import find_overdue_checkins
from app.modules.reservations.queue_processing import run_queue_cleanup_pass, run_queue_pass
from app.modules.reservations.terminal_delivery import run_terminal_delivery_pass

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
    process_offers: Callable[[], None] | None = None,
    process_notifications: Callable[[], None] | None = None,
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

        try:
            run_completion_pass(clock(), session_factory)
        except Exception:
            logger.exception("Completion pass failed; retrying on the next poll")

        if process_offers is not None:
            try:
                process_offers()
            except Exception:  # noqa: BLE001 -- keep polling after any scheduled task failure
                logger.error("Offer pass failed; retrying on the next poll")

        if process_notifications is not None:
            try:
                process_notifications()
            except Exception:
                logger.error("Notification pass failed; retrying on the next poll")

        elapsed_seconds = monotonic_clock() - pass_started_at
        wait(max(0.0, interval_seconds - elapsed_seconds))


def run_completion_pass(as_of: datetime, session_factory: SessionFactory) -> int:
    """Process each ended booking in its own retryable local transaction."""
    with session_factory() as session:
        reservation_ids = find_due_completions(session, as_of)
    changed = 0
    for reservation_id in reservation_ids:
        try:
            with session_factory() as session:
                if complete_reservation(session, reservation_id, as_of):
                    changed += 1
        except Exception:
            logger.exception("Failed to complete reservation %s", reservation_id)
    return changed


def run_notification_pass(session_factory: SessionFactory) -> int:
    """Run both bounded notice passes; one failure must not prevent the other."""
    completed = 0
    for name, process in (
        ("Offer", run_offer_notification_pass),
        ("Room reminder", run_room_reminder_pass),
        ("Booking", run_booking_notification_pass),
    ):
        try:
            completed += process(session_factory)
        except Exception:
            logger.error("%s notification pass failed; retrying on the next poll", name)
    return completed


def main() -> None:
    settings = get_settings()
    if settings.backend_internal_token is None or settings.waitlist_internal_token is None:
        raise RuntimeError("BACKEND_INTERNAL_TOKEN and WAITLIST_INTERNAL_TOKEN are required for startup")
    with httpx.Client(trust_env=False) as client:  # noqa: SIM117 -- retain existing executor lifetime
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="reservation-work") as executor:
            offer_pass: Future[None] | None = None
            notification_pass: Future[int] | None = None

            def process_offer_work() -> None:
                # Delivery is independent of completed queue-operation selection.
                try:
                    run_claim_delivery_pass(SessionLocal, client, settings)
                except SQLAlchemyError as exc:
                    logger.error("Claim delivery scan failed (%s); retrying next pass", type(exc).__name__)
                try:
                    run_terminal_delivery_pass(SessionLocal, client, settings)
                except SQLAlchemyError as exc:
                    logger.error("Terminal delivery scan failed (%s); retrying next pass", type(exc).__name__)
                run_queue_pass(SessionLocal, client, settings, cap_checker=has_offer_capacity)

            def schedule_offers() -> None:
                nonlocal offer_pass
                # Local cleanup still runs while a prior HTTP pass is in flight.
                try:
                    run_offer_cleanup_pass(SessionLocal)
                except SQLAlchemyError as exc:
                    logger.error("Offer cleanup scan failed (%s); retrying next poll", type(exc).__name__)
                try:
                    run_queue_cleanup_pass(SessionLocal)
                except SQLAlchemyError as exc:
                    logger.error("Queue cleanup scan failed (%s); retrying next poll", type(exc).__name__)
                if offer_pass is not None:
                    if not offer_pass.done():
                        return
                    if offer_pass.exception() is not None:
                        logger.error("Offer pass failed; retrying on the next poll")
                offer_pass = executor.submit(
                    process_offer_work,
                )

            def schedule_notifications() -> None:
                nonlocal notification_pass
                if notification_pass is not None:
                    if not notification_pass.done():
                        return
                    if notification_pass.exception() is not None:
                        logger.error("Notification pass failed; retrying on the next poll")
                notification_pass = executor.submit(run_notification_pass, SessionLocal)

            run_no_show_loop(
                SessionLocal, process_offers=schedule_offers,
                process_notifications=schedule_notifications,
            )


if __name__ == "__main__":
    main()
