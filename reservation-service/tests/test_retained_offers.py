"""Retained preflight with real local storage and simulated state receiver."""

import json
from datetime import timedelta
from unittest.mock import Mock, patch

import httpx
import pytest
from sqlalchemy import event, text

from app.models import Offer
from app.modules.reservations.offer_cleanup import run_offer_cleanup_pass
from app.modules.reservations.retained_offers import reconcile_retained_offers
from test_offer_claims import claim
from test_queue_processing import NOW, run, snapshot
from test_queue_processing import context as queue_context
from test_queue_processing import engine as queue_engine

context = queue_context
engine = queue_engine


@pytest.fixture
def pending(context):
    run(context)
    return snapshot(context)[2][0].id


def reconcile(context, state="CANCELLED", *, handler=None, factory=None):
    if handler is None:
        def handler(request):
            return httpx.Response(200, json={**json.loads(request.content), "status": state})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return reconcile_retained_offers(factory or context.factory, client, context.settings, clock=lambda: NOW)


def test_cancelled_entry_is_marked_cleaned_and_history_preserved(context, pending):
    before = snapshot(context)
    result = reconcile(context)
    operation, attempts, offers, holds = snapshot(context)
    assert result.checked == result.repaired == 1 and result.unresolved == 0
    assert offers[0].leave_requested_at == NOW and offers[0].status == "INVALIDATED"
    assert offers[0].close_reason == "WAITLIST_ENTRY_NOT_ACTIVE"
    assert offers[0].ready_at == before[2][0].ready_at
    assert attempts[0].status == "ACKNOWLEDGED" and attempts[0].reconciliation_status == "REQUIRED"
    assert len(attempts) == 1 and operation.status == "PROCESSING"
    assert holds[0].queue_operation_id == operation.id
    assert reconcile(context).checked == 0


@pytest.mark.parametrize("state", ["OFFERED", "CLAIMED", "OFFER_EXPIRED"])
def test_other_remote_states_have_distinct_repairs(context, pending, state):
    result = reconcile(context, state)
    _, attempts, offers, holds = snapshot(context)
    if state == "OFFERED":
        assert result.unchanged == 1 and offers[0].status == "PENDING"
    elif state == "CLAIMED":
        assert result.unresolved == 1 and offers[0].status == "PENDING"
        assert holds[0].offer_id == pending
    else:
        assert result.repaired == 1 and offers[0].status == "INVALIDATED"
        assert offers[0].leave_requested_at is None
        assert attempts[0].reconciliation_status == "REQUIRED"


@pytest.mark.parametrize("failure", ["missing", "timeout", "conflict", "binding", "wrong_id", "extra", "waiting", "invalid"])
def test_failed_reads_never_change_local_state(context, pending, failure):
    def handler(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("lost", request=request)
        if failure == "missing":
            return httpx.Response(404, json={})
        if failure in ("conflict", "binding"):
            return httpx.Response(409, json={"detail": {"code": "OPERATION_CONFLICT" if failure == "binding" else "WAITLIST_ENTRY_NOT_ACTIVE"}})
        if failure == "invalid":
            return httpx.Response(200, text="not json")
        body = {**json.loads(request.content), "status": "CANCELLED"}
        if failure == "wrong_id":
            body["entryId"] = "999"
        elif failure == "extra":
            body["extra"] = True
        else:
            body["status"] = "WAITING"
        return httpx.Response(200, json=body)
    assert reconcile(context, handler=handler).unresolved == 1
    _, attempts, offers, holds = snapshot(context)
    assert offers[0].status == "PENDING" and offers[0].leave_requested_at is None
    assert attempts[0].reconciliation_status == "NONE" and holds[0].offer_id == pending


def test_http_has_no_local_locks_and_repair_rechecks_after_claim(context, pending):
    def handler(request):
        assert request.url.path == "/api/v1/internal/waitlists/offer-state"
        assert request.headers["Authorization"] == "Service " + context.settings.waitlist_internal_token.get_secret_value()
        with context.factory() as db:
            db.execute(text("SELECT id FROM offers FOR UPDATE NOWAIT"))
            db.execute(text("SELECT id FROM queue_processing_operations FOR UPDATE NOWAIT"))
        accepted = claim(context, pending)
        assert accepted["status"] == "CONFIRMED"
        return httpx.Response(200, json={**json.loads(request.content), "status": "CANCELLED"})
    assert reconcile(context, handler=handler).unresolved == 1
    assert snapshot(context)[2][0].status == "CLAIMED"
    assert snapshot(context)[3][0].reservation_id is not None


def test_closed_during_read_is_not_resurrected(context, pending):
    def handler(request):
        run_offer_cleanup_pass(context.factory, clock=lambda: NOW + timedelta(minutes=5))
        return httpx.Response(200, json={**json.loads(request.content), "status": "CANCELLED"})
    assert reconcile(context, handler=handler).changed == 1
    assert snapshot(context)[2][0].status == "EXPIRED"


def test_marker_survives_interruption_and_existing_worker_repairs(context, pending):
    with patch("app.modules.reservations.retained_offers.cleanup_pending_offer", side_effect=RuntimeError("interrupted")):
        assert reconcile(context).unresolved == 1
    assert snapshot(context)[2][0].leave_requested_at == NOW
    assert snapshot(context)[2][0].status == "PENDING"
    assert run_offer_cleanup_pass(context.factory, clock=lambda: NOW) == 1
    assert snapshot(context)[2][0].status == "INVALIDATED"


def test_existing_marker_is_reused_when_remote_leave_was_interrupted(context, pending):
    with context.factory() as db:
        db.get(Offer, pending).leave_requested_at = NOW
        db.commit()
    assert reconcile(context, "OFFERED").repaired == 1
    assert snapshot(context)[2][0].leave_requested_at == NOW


def test_expired_entry_repair_rolls_back_on_commit_failure(context, pending):
    def fail(_db):
        from sqlalchemy.exc import DisconnectionError
        raise DisconnectionError()
    def factory():
        db = context.factory()
        event.listen(db, "before_commit", fail)
        return db
    assert reconcile(context, "OFFER_EXPIRED", factory=factory).unresolved == 1
    assert snapshot(context)[2][0].status == "PENDING"
    assert snapshot(context)[3][0].offer_id == pending


def test_preflight_refuses_enabled_claims_before_reading_storage(context):
    settings = context.settings.model_copy(update={"reservation_claims_enabled": True})
    factory, client = Mock(), Mock()
    with pytest.raises(ValueError, match="requires"):
        reconcile_retained_offers(factory, client, settings)
    factory.assert_not_called()
    client.request.assert_not_called()


@pytest.mark.parametrize("unresolved,expected", [(0, 0), (1, 1)])
def test_command_exit_code_does_not_enable_claims(unresolved, expected, capsys):
    from app import reconcile_retained_offers as command
    from app.modules.reservations.retained_offers import PreflightResult
    settings = Mock(reservation_claims_enabled=False)
    with patch.object(command, "get_settings", return_value=settings), \
            patch.object(command, "reconcile_retained_offers", return_value=PreflightResult(unresolved=unresolved)):
        assert command.main() == expected
    assert "Claims remain disabled" in capsys.readouterr().out
    assert settings.reservation_claims_enabled is False
