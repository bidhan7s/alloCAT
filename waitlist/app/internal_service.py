"""Internal queue selection and acknowledgment with durable results."""

from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import (
    DisconnectionError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    TimeoutError,
)
from sqlalchemy.orm import Session

from app.errors import dependency_unavailable, waitlist_error
from app.models import WaitlistEntry, WaitlistOperation
from app.models.waitlist_operation import JsonValue
from app.repository import find_next_waiting_entry, get_entry_for_update, read_operation
from app.schemas import MAX_ID


def _record_id(value: int) -> str:
    if type(value) is not int or not 0 < value <= MAX_ID:
        raise waitlist_error(422, "VALIDATION_ERROR", "IDs must be positive database integers.")
    return str(value)


def _selection_request(
    operation_id: UUID, resource_id: int, start: datetime, end: datetime,
    excluded_entry_ids: tuple[int, ...],
) -> tuple[dict[str, JsonValue], datetime, datetime]:
    if not isinstance(operation_id, UUID):
        raise waitlist_error(422, "VALIDATION_ERROR", "An operation UUID is required.")
    if (
        not isinstance(start, datetime) or not isinstance(end, datetime)
        or start.utcoffset() is None or end.utcoffset() is None
    ):
        raise waitlist_error(422, "VALIDATION_ERROR", "Times must include a UTC offset.")
    try:
        start, end = start.astimezone(UTC), end.astimezone(UTC)
    except (OverflowError, ValueError) as exc:
        raise waitlist_error(422, "VALIDATION_ERROR", "Times must be representable in UTC.") from exc
    if end <= start:
        raise waitlist_error(422, "INVALID_TIME_RANGE", "Start must be before end.")
    request: dict[str, JsonValue] = {
        "operationId": str(operation_id), "resourceId": _record_id(resource_id),
        "desiredStart": start.isoformat(), "desiredEnd": end.isoformat(),
        "excludedEntryIds": [_record_id(entry_id) for entry_id in excluded_entry_ids],
    }
    return request, start, end


def _selection_response(operation_id: UUID, entry: WaitlistEntry | None) -> dict[str, JsonValue]:
    candidate: dict[str, JsonValue] | None = None
    if entry is not None:
        candidate = {
            "id": str(entry.id), "userId": str(entry.user_id),
            "resourceId": str(entry.resource_id),
            "desiredStart": entry.desired_start.astimezone(UTC).isoformat(),
            "desiredEnd": entry.desired_end.astimezone(UTC).isoformat(),
        }
    return {"operationId": str(operation_id), "entry": candidate}


def _replay_selection(
    session: Session, operation: WaitlistOperation, request: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    if operation.request_payload != request:
        raise waitlist_error(
            409, "OPERATION_CONFLICT", "That operation ID was used for a different request.",
        )
    if operation.entry_id is not None:
        entry = get_entry_for_update(session, operation.entry_id)
        if entry is None or entry.status not in ("WAITING", "OFFERED"):
            raise waitlist_error(
                409, "WAITLIST_ENTRY_NOT_ACTIVE", "The selected entry is no longer active.",
            )
        if entry.status == "OFFERED":
            acknowledgment = read_operation(session, "ACKNOWLEDGE", operation.operation_id)
            if (
                acknowledgment is None or acknowledgment.http_status != 200
                or acknowledgment.entry_id != entry.id or acknowledgment.offer_id is None
            ):
                raise waitlist_error(
                    409, "OPERATION_CONFLICT", "Another operation has offered this entry.",
                )
    return deepcopy(operation.response_payload)


def select_queue_entry(
    session: Session, operation_id: UUID, resource_id: int,
    desired_start: datetime, desired_end: datetime, *, excluded_entry_ids: tuple[int, ...] = (),
) -> dict[str, JsonValue]:
    """Save one selection result; identical retries reuse it after state checks."""
    request, start, end = _selection_request(
        operation_id, resource_id, desired_start, desired_end, excluded_entry_ids,
    )
    try:
        try:
            operation = read_operation(session, "SELECT", operation_id)
            if operation is None:
                candidate = find_next_waiting_entry(
                    session, resource_id, start, end, excluded_entry_ids=excluded_entry_ids,
                )
                operation = WaitlistOperation(
                    operation_type="SELECT", operation_id=operation_id,
                    request_payload=request, response_payload=_selection_response(
                        operation_id, candidate,
                    ),
                    http_status=200, entry_id=candidate.id if candidate is not None else None,
                )
                session.add(operation)
                session.flush()
        except IntegrityError as exc:
            session.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint != "waitlist_operations_pkey":
                raise
            # A concurrent request committed first. Read its durable result.
            operation = read_operation(session, "SELECT", operation_id)
            if operation is None:
                raise
        result = _replay_selection(session, operation, request)
        session.commit()
        return result
    except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
        session.rollback()
        raise dependency_unavailable(
            "WAITLIST_STORAGE_UNAVAILABLE", "The waitlist is unavailable. Please try again.",
        ) from exc
    except Exception:
        session.rollback()
        raise


def _acknowledgment_record(
    operation_id: UUID, entry_id: int, offer_id: int, request: dict[str, JsonValue],
    conflict: tuple[str, str] | None = None,
) -> WaitlistOperation:
    if conflict is None:
        response: dict[str, JsonValue] = {**request, "status": "OFFERED"}
    else:
        code, message = conflict
        response = {"detail": {"code": code, "message": message, "fieldErrors": []}}
    return WaitlistOperation(
        operation_type="ACKNOWLEDGE", operation_id=operation_id,
        request_payload=request, response_payload=response,
        http_status=200 if conflict is None else 409, entry_id=entry_id, offer_id=offer_id,
    )


def _prepare_acknowledgment(
    session: Session, operation_id: UUID, entry_id: int, offer_id: int,
    request: dict[str, JsonValue],
) -> WaitlistOperation:
    saved = read_operation(session, "ACKNOWLEDGE", operation_id)
    if saved is not None:
        return saved
    selection = read_operation(session, "SELECT", operation_id)
    if selection is None or selection.http_status != 200 or selection.entry_id != entry_id:
        return _acknowledgment_record(operation_id, entry_id, offer_id, request, (
            "OPERATION_CONFLICT", "Acknowledgment must match a saved nonempty selection.",
        ))

    entry = get_entry_for_update(session, entry_id)
    # Another acknowledgment may have committed while this request waited.
    saved = read_operation(session, "ACKNOWLEDGE", operation_id)
    if saved is not None:
        return saved
    if entry is None or entry.status not in ("WAITING", "OFFERED"):
        return _acknowledgment_record(operation_id, entry_id, offer_id, request, (
            "WAITLIST_ENTRY_NOT_ACTIVE", "The selected entry is no longer active.",
        ))
    if entry.status == "OFFERED":
        return _acknowledgment_record(operation_id, entry_id, offer_id, request, (
            "OPERATION_CONFLICT", "Another operation has offered this entry.",
        ))
    entry.status = "OFFERED"
    return _acknowledgment_record(operation_id, entry_id, offer_id, request)


def _store_acknowledgment(session: Session, operation: WaitlistOperation) -> WaitlistOperation:
    try:
        session.add(operation)
        session.flush()
    except IntegrityError as exc:
        operation_id = operation.operation_id
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint != "waitlist_operations_pkey":
            raise
        saved = read_operation(session, "ACKNOWLEDGE", operation_id)
        if saved is None:
            raise
        return saved
    return operation


def acknowledge_queue_offer(
    session: Session, operation_id: UUID, entry_id: int, offer_id: int,
) -> dict[str, JsonValue]:
    """Record an offer once, saving entry state and acknowledgment together."""
    if not isinstance(operation_id, UUID):
        raise waitlist_error(422, "VALIDATION_ERROR", "An operation UUID is required.")
    request: dict[str, JsonValue] = {
        "operationId": str(operation_id),
        "entryId": _record_id(entry_id), "offerId": _record_id(offer_id),
    }
    try:
        try:
            operation = _prepare_acknowledgment(session, operation_id, entry_id, offer_id, request)
            operation = _store_acknowledgment(session, operation)
        except IntegrityError as exc:
            # The failed transaction, including its entry change, was rolled back.
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint not in {
                "uq_waitlist_operations_acknowledged_entry",
                "uq_waitlist_operations_acknowledged_offer",
            }:
                raise
            operation = _store_acknowledgment(session, _acknowledgment_record(
                operation_id, entry_id, offer_id, request,
                ("OPERATION_CONFLICT", "That entry or offer already has an acknowledgment."),
            ))
        if operation.request_payload != request:
            raise waitlist_error(
                409, "OPERATION_CONFLICT", "That operation ID was used for a different request.",
            )
        response, status = deepcopy(operation.response_payload), operation.http_status
        session.commit()
    except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
        session.rollback()
        raise dependency_unavailable(
            "WAITLIST_STORAGE_UNAVAILABLE", "The waitlist is unavailable. Please try again.",
        ) from exc
    except Exception:
        session.rollback()
        raise

    # Raise recorded domain errors after committing their durable result.
    if status == 409:
        detail = response.get("detail")
        if not isinstance(detail, dict):
            raise RuntimeError("Stored acknowledgment conflict has no error detail")
        code, message = detail.get("code"), detail.get("message")
        if not isinstance(code, str) or not isinstance(message, str):
            raise RuntimeError("Stored acknowledgment conflict has invalid error detail")
        raise waitlist_error(409, code, message)
    return response
