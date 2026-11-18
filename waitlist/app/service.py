"""Waitlist-only transactions; joining never claims resource capacity."""

from datetime import UTC
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import waitlist_error
from app.models import WaitlistEntry
from app.models.waitlist_entry import ACTIVE_WAITLIST_STATUSES
from app.repository import personal_entries_with_positions
from app.schemas import PersonalWaitlist, WaitlistItem, WaitlistJoin
from app.offer_binding import OfferBinding, offered_binding
from app.offer_client import leave_unavailable


def entry_item(entry: WaitlistEntry, position: int | None) -> WaitlistItem:
    return WaitlistItem(
        id=str(entry.id), resource_id=str(entry.resource_id),
        desired_start=entry.desired_start.astimezone(UTC),
        desired_end=entry.desired_end.astimezone(UTC), status=entry.status,
        created_at=entry.created_at.astimezone(UTC), position=position,
    )


def list_personal(session: Session, user_id: int) -> PersonalWaitlist:
    return PersonalWaitlist(items=[
        entry_item(entry, position)
        for entry, position in personal_entries_with_positions(session, user_id)
    ])


def join_waitlist(session: Session, user_id: int, data: WaitlistJoin) -> WaitlistItem:
    entry = WaitlistEntry(
        user_id=user_id, resource_id=data.resource_id,
        desired_start=data.desired_start, desired_end=data.desired_end,
    )
    try:
        session.add(entry)
        session.flush()
        result = next(
            entry_item(row, position)
            for row, position in personal_entries_with_positions(session, user_id)
            if row.id == entry.id
        )
        session.commit()
        return result
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_waitlist_entries_active_interval":
            raise waitlist_error(
                409, "WAITLIST_ENTRY_EXISTS", "You already have an active entry for this interval.",
            ) from exc
        raise
    except Exception:
        session.rollback()
        raise


def leave_waitlist(
    session: Session, user_id: int, entry_id: int, *,
    decide_offer_leave: Callable[[OfferBinding], str] | None = None,
) -> WaitlistItem:
    try:
        entry = session.scalar(
            select(WaitlistEntry)
            .where(WaitlistEntry.id == entry_id, WaitlistEntry.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if entry is None:
            raise waitlist_error(404, "WAITLIST_ENTRY_NOT_FOUND", "That entry could not be found.")
        if entry.status not in (*ACTIVE_WAITLIST_STATUSES, "CANCELLED"):
            raise waitlist_error(409, "WAITLIST_ENTRY_NOT_ACTIVE", "This entry is no longer active.")
        if entry.status == "OFFERED":
            binding = offered_binding(session, entry)
            # Never hold a Waitlist transaction or row lock across HTTP.
            session.rollback()
            if decide_offer_leave is None:
                raise leave_unavailable()
            outcome = decide_offer_leave(binding)
            if outcome not in ("LEAVE_RECORDED", "CLOSED", "CLAIMED"):
                raise leave_unavailable()
            entry = session.scalar(
                select(WaitlistEntry)
                .where(WaitlistEntry.id == entry_id, WaitlistEntry.user_id == user_id)
                .with_for_update().execution_options(populate_existing=True)
            )
            if entry is None or offered_binding(session, entry) != binding:
                raise waitlist_error(409, "OPERATION_CONFLICT", "The offer binding has changed.")
            if entry.status == "OFFERED" and outcome == "CLAIMED":
                entry.status = "CLAIMED"
                session.commit()
                # This domain rejection must not roll back the committed repair.
                raise waitlist_error(
                    409, "WAITLIST_ENTRY_NOT_ACTIVE", "This offer has already been claimed.",
                )
            if entry.status not in ("OFFERED", "CANCELLED"):
                raise waitlist_error(409, "WAITLIST_ENTRY_NOT_ACTIVE", "This entry is no longer active.")
            if outcome == "CLAIMED":
                raise waitlist_error(409, "WAITLIST_ENTRY_NOT_ACTIVE", "This entry is no longer active.")
        if entry.status != "CANCELLED":
            entry.status = "CANCELLED"
        result = entry_item(entry, None)
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
