"""Durable release-to-offer processing with short local transactions."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.internal_clients import (
    QueueEntry,
    acknowledge_queue_offer,
    fetch_internal_account,
    fetch_internal_resource,
    select_queue_entry,
)
from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt, ResourceAllocation

SessionFactory = Callable[[], Session]
CapChecker = Callable[[Session, int, datetime], bool]
Clock = Callable[[], datetime]
logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Work:
    operation_id: int
    attempt_id: UUID
    status: str
    resource_id: int
    queue_start: datetime
    queue_end: datetime
    excluded: tuple[int, ...]
    entry_id: int | None
    user_id: int | None
    offer_id: int | None


def _operation(db: Session, operation_id: int) -> QueueProcessingOperation | None:
    return db.scalar(select(QueueProcessingOperation).where(
        QueueProcessingOperation.id == operation_id,
    ).with_for_update().execution_options(populate_existing=True))


def _attempt(db: Session, attempt_id: UUID) -> QueueSelectionAttempt:
    row = db.scalar(select(QueueSelectionAttempt).where(
        QueueSelectionAttempt.operation_id == attempt_id,
    ).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise RuntimeError("Missing persisted selection attempt")
    return row


def _offer(db: Session, attempt: QueueSelectionAttempt) -> Offer | None:
    return db.scalar(select(Offer).where(
        Offer.selection_operation_id == attempt.operation_id,
    ).with_for_update().execution_options(populate_existing=True))


def _hold(db: Session, operation: QueueProcessingOperation, offer: Offer | None) -> ResourceAllocation:
    owner = (ResourceAllocation.offer_id == offer.id if offer is not None
             else ResourceAllocation.queue_operation_id == operation.id)
    row = db.scalar(select(ResourceAllocation).where(
        owner, ResourceAllocation.released_at.is_(None),
    ).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise RuntimeError("Missing protected allocation")
    return row


def _time_reason(operation: QueueProcessingOperation, now: datetime) -> str | None:
    if now >= operation.queue_end:
        return "INTERVAL_ENDED"
    if operation.queue_end - max(now, operation.queue_start) < timedelta(minutes=15):
        return "INSUFFICIENT_TIME"
    return None


def _close(
    db: Session, operation: QueueProcessingOperation, now: datetime, reason: str,
) -> None:
    attempt = db.scalar(select(QueueSelectionAttempt).where(
        QueueSelectionAttempt.queue_processing_id == operation.id,
    ).order_by(QueueSelectionAttempt.attempt_number.desc()).limit(1).with_for_update())
    offer = _offer(db, attempt) if attempt is not None else None
    live_offer = offer if offer is not None and offer.status == "AWAITING_ACK" else None
    _hold(db, operation, live_offer).released_at = now
    if live_offer is not None:
        live_offer.status, live_offer.closed_at, live_offer.close_reason = "INVALIDATED", now, reason
        # An acknowledgment may already have succeeded remotely or be in flight.
        attempt.reconciliation_status = "REQUIRED"
    if attempt is not None and attempt.status in ("PREPARED", "SELECTED", "OFFER_SAVED"):
        attempt.status, attempt.finished_at, attempt.result_code = "CLOSED", now, reason
    operation.status, operation.finished_at, operation.close_reason = "CLOSED", now, reason


def cleanup_operation(operation_id: int, session_factory: SessionFactory, clock: Clock) -> None:
    with session_factory() as db, db.begin():
        operation = _operation(db, operation_id)
        if operation is not None and operation.status in ("PROCESSING", "AWAITING_ACK"):
            now = clock()
            reason = _time_reason(operation, now)
            if reason is not None:
                _close(db, operation, now, reason)


def _prepare(operation_id: int, session_factory: SessionFactory, clock: Clock) -> Work | None:
    with session_factory() as db, db.begin():
        operation = _operation(db, operation_id)
        if operation is None or operation.status not in ("PROCESSING", "AWAITING_ACK"):
            return None
        now = clock()
        reason = _time_reason(operation, now)
        if reason is not None:
            _close(db, operation, now, reason)
            return None
        attempts = list(db.scalars(select(QueueSelectionAttempt).where(
            QueueSelectionAttempt.queue_processing_id == operation.id,
        ).order_by(QueueSelectionAttempt.attempt_number).with_for_update()))
        if any(a.reconciliation_status == "REQUIRED" for a in attempts):
            return None
        attempt = attempts[-1] if attempts else None
        continuation = False
        if (operation.status == "PROCESSING" and attempt is not None
                and attempt.status == "ACKNOWLEDGED" and attempt.reconciliation_status == "DONE"):
            previous_offer = _offer(db, attempt)
            continuation = (previous_offer is not None and previous_offer.ready_at is not None
                            and previous_offer.closed_at is not None
                            and previous_offer.status in ("DECLINED", "EXPIRED", "INVALIDATED"))
            if continuation:
                # Confirm protection before preparing another recipient. The old
                # acknowledged attempt and terminal offer remain immutable history.
                _hold(db, operation, None)
        if attempt is None or attempt.status in ("SKIPPED", "CONFLICT") or continuation:
            excluded = sorted({a.selected_entry_id for a in attempts if a.selected_entry_id is not None})
            attempt = QueueSelectionAttempt(
                operation_id=uuid4(), queue_processing_id=operation.id,
                attempt_number=len(attempts) + 1, excluded_entry_ids=excluded,
                status="PREPARED", created_at=now, updated_at=now,
            )
            db.add(attempt)
            db.flush()
        if attempt.status not in ("PREPARED", "SELECTED", "OFFER_SAVED"):
            return None
        offer = _offer(db, attempt)
        return Work(operation.id, attempt.operation_id, attempt.status, operation.resource_id,
                    operation.queue_start, operation.queue_end, tuple(attempt.excluded_entry_ids),
                    attempt.selected_entry_id, attempt.selected_user_id,
                    offer.id if offer is not None else None)


def _current(
    db: Session, work: Work, clock: Clock,
) -> tuple[QueueProcessingOperation, QueueSelectionAttempt, datetime] | None:
    operation = _operation(db, work.operation_id)
    if operation is None or operation.status not in ("PROCESSING", "AWAITING_ACK"):
        return None
    attempt = _attempt(db, work.attempt_id)
    if attempt.status != work.status or attempt.reconciliation_status == "REQUIRED":
        return None
    now = clock()
    reason = _time_reason(operation, now)
    if reason is not None:
        _close(db, operation, now, reason)
        return None
    return operation, attempt, now


def _save_selection(
    work: Work, entry: QueueEntry | None, session_factory: SessionFactory, clock: Clock,
) -> None:
    with session_factory() as db, db.begin():
        current = _current(db, work, clock)
        if current is None:
            return
        operation, attempt, now = current
        if entry is None:
            _close(db, operation, now, "QUEUE_EXHAUSTED")
            attempt.status, attempt.result_code = "EMPTY", None
        else:
            attempt.selected_entry_id, attempt.selected_user_id = int(entry.id), int(entry.user_id)
            attempt.status, attempt.updated_at = "SELECTED", now


def _save_offer(
    work: Work, ineligible: str | None, session_factory: SessionFactory,
    clock: Clock, cap_checker: CapChecker,
) -> None:
    with session_factory() as db, db.begin():
        current = _current(db, work, clock)
        if current is None:
            return
        operation, attempt, now = current
        if ineligible == "RESOURCE_INELIGIBLE":
            _close(db, operation, now, ineligible)
            return
        if attempt.selected_user_id is None:
            raise RuntimeError("Selected attempt has no account")
        if ineligible is None and not cap_checker(db, attempt.selected_user_id, now):
            ineligible = "CAP_REACHED"
        now = clock()
        reason = _time_reason(operation, now)
        if reason is not None:
            _close(db, operation, now, reason)
            return
        if ineligible is not None:
            attempt.status, attempt.result_code, attempt.finished_at = "SKIPPED", ineligible, now
            return
        offer = Offer(
            selection_operation_id=attempt.operation_id,
            waitlist_entry_id=attempt.selected_entry_id, user_id=attempt.selected_user_id,
            resource_id=operation.resource_id, queue_start=operation.queue_start,
            queue_end=operation.queue_end, start_time=operation.protected_start,
            end_time=operation.protected_end, status="AWAITING_ACK", created_at=now,
        )
        db.add(offer)
        db.flush()
        hold = _hold(db, operation, None)
        hold.queue_operation_id, hold.offer_id = None, offer.id
        attempt.status, attempt.updated_at = "OFFER_SAVED", now
        operation.status = "AWAITING_ACK"


def _conflict(
    work: Work, code: str, session_factory: SessionFactory, clock: Clock,
) -> None:
    with session_factory() as db, db.begin():
        current = _current(db, work, clock)
        if current is None:
            return
        operation, attempt, now = current
        offer = _offer(db, attempt)
        if offer is not None:
            hold = _hold(db, operation, offer)
            offer.status, offer.closed_at, offer.close_reason = "INVALIDATED", now, code
            hold.released_at = now
            db.flush()
            db.add(ResourceAllocation(
                resource_id=operation.resource_id, start_time=operation.protected_start,
                end_time=operation.protected_end, queue_operation_id=operation.id,
            ))
            operation.status = "PROCESSING"
        attempt.status, attempt.finished_at, attempt.result_code = "CONFLICT", now, code
        if code != "WAITLIST_ENTRY_NOT_ACTIVE" or attempt.selected_entry_id is None:
            # A lost selection response can leave us without the entry to exclude.
            attempt.reconciliation_status = "REQUIRED"


def _ready(work: Work, session_factory: SessionFactory, clock: Clock, ttl: timedelta) -> None:
    with session_factory() as db, db.begin():
        operation = _operation(db, work.operation_id)
        if operation is None:
            return
        attempt = _attempt(db, work.attempt_id)
        offer = _offer(db, attempt)
        if offer is None or offer.id != work.offer_id:
            return
        now = clock()
        if offer.acknowledged_at is None:
            offer.acknowledged_at = now
        if operation.status != "AWAITING_ACK" or attempt.status != "OFFER_SAVED" or offer.status != "AWAITING_ACK":
            # Recording a late remote success does not make a terminal offer ready.
            if offer.status == "INVALIDATED":
                attempt.reconciliation_status = "REQUIRED"
            return
        reason = _time_reason(operation, now)
        if reason is not None:
            _close(db, operation, now, reason)
            return
        offer.status, offer.ready_at = "PENDING", now
        offer.expires_at = min(now + ttl, offer.end_time)
        attempt.status, attempt.finished_at, attempt.updated_at = "ACKNOWLEDGED", now, now
        operation.status, operation.finished_at = "COMPLETED", now


def process_queue_operation(
    operation_id: int, session_factory: SessionFactory, client: httpx.Client,
    settings: Settings, *, cap_checker: CapChecker, clock: Clock = utc_now,
) -> None:
    """Resume saved steps; no network request runs inside a local transaction."""
    if not callable(cap_checker):
        raise RuntimeError("An explicit offer capacity checker is required")
    # Bound skips per pass so a large ineligible queue cannot monopolize the worker.
    for _ in range(16):
        work = _prepare(operation_id, session_factory, clock)
        if work is None:
            return
        try:
            if work.status == "PREPARED":
                entry = select_queue_entry(
                    work.attempt_id, work.resource_id, work.queue_start, work.queue_end,
                    client, settings, excluded_entry_ids=work.excluded,
                )
                _save_selection(work, entry, session_factory, clock)
            elif work.status == "SELECTED":
                if work.user_id is None:
                    raise RuntimeError("Selected attempt has no account")
                account = fetch_internal_account(work.user_id, client, settings)
                resource = fetch_internal_resource(work.resource_id, client, settings)
                reason = None
                if resource is None or resource.status != "ACTIVE":
                    reason = "RESOURCE_INELIGIBLE"
                elif account is None or account.status != "ACTIVE" or account.role != "student":
                    reason = "ACCOUNT_INELIGIBLE"
                _save_offer(work, reason, session_factory, clock, cap_checker)
            else:
                if work.entry_id is None or work.offer_id is None:
                    raise RuntimeError("Saved offer has incomplete identifiers")
                acknowledge_queue_offer(work.attempt_id, work.entry_id, work.offer_id, client, settings)
                _ready(work, session_factory, clock,
                       timedelta(minutes=settings.reservation_offer_ttl_minutes))
        except HTTPException as exc:
            code = exc.detail.get("code") if isinstance(exc.detail, dict) else None
            if exc.status_code == 409 and code in ("OPERATION_CONFLICT", "WAITLIST_ENTRY_NOT_ACTIVE"):
                _conflict(work, code, session_factory, clock)
                continue
            raise
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint != "uq_offers_live_entry":
                raise
            _conflict(work, "OPERATION_CONFLICT", session_factory, clock)


def run_queue_cleanup_pass(
    session_factory: SessionFactory, *, clock: Clock = utc_now,
) -> list[int]:
    """Release unusable processing protection without any remote dependency."""
    with session_factory() as db:
        ids = list(db.scalars(select(QueueProcessingOperation.id).where(
            QueueProcessingOperation.status.in_(("PROCESSING", "AWAITING_ACK")),
        ).order_by(QueueProcessingOperation.id)))
    # Clean every local interval before contacting any remote dependency.
    for operation_id in ids:
        try:
            cleanup_operation(operation_id, session_factory, clock)
        except Exception:
            logger.error("Queue cleanup failed for operation %s; retrying next pass", operation_id)
    return ids


def run_queue_pass(
    session_factory: SessionFactory, client: httpx.Client, settings: Settings,
    *, cap_checker: CapChecker, clock: Clock = utc_now,
) -> None:
    if not callable(cap_checker):
        raise RuntimeError("An explicit offer capacity checker is required")
    ids = run_queue_cleanup_pass(session_factory, clock=clock)
    for operation_id in ids:
        try:
            process_queue_operation(operation_id, session_factory, client, settings,
                                    cap_checker=cap_checker, clock=clock)
        except Exception:
            logger.error("Queue processing failed for operation %s; retrying next pass", operation_id)
