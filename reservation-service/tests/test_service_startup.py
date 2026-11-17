"""Validate API/worker entry points without touching a database or local env files."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKENS = {
    "BACKEND_INTERNAL_TOKEN": "backend-startup-test-" + "a" * 32,
    "WAITLIST_INTERNAL_TOKEN": "waitlist-startup-test-" + "b" * 32,
}
API_START = """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    assert client.get('/health/live').status_code == 200
"""


def environment():
    return {
        **os.environ, **TOKENS,
        "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", ""),
        "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
    }


@pytest.mark.parametrize("command", [["-c", API_START], ["-m", "app.worker"]],
                         ids=["api", "worker"])
@pytest.mark.parametrize("field", TOKENS)
@pytest.mark.parametrize("value", [None, "", " \t", "invalid-credential-" + "x" * 32 + "!"])
def test_entry_points_reject_missing_blank_or_invalid_tokens(tmp_path, command, field, value):
    env = environment()
    env.pop(field)
    if value is not None:
        env[field] = value
    result = subprocess.run(
        [sys.executable, *command], cwd=tmp_path, env=env,
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert field in output or field.lower() in output
    for token in TOKENS.values():
        assert token not in output
    if value and value.strip():
        assert value not in output


def test_api_starts_with_both_credentials(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", API_START], cwd=tmp_path, env=environment(),
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_worker_starts_processing_only_after_configuration_validation(monkeypatch):
    from app import worker
    from app.core.config import Settings

    settings = Settings(_env_file=None, **{
        "database_url": environment()["DATABASE_URL"],
        **{field.lower(): token for field, token in TOKENS.items()},
    })
    loop = Mock()
    offers = Mock()
    notifications = Mock(return_value=0)
    offer_notifications = Mock(return_value=0)
    reminders = Mock(return_value=0)
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "run_no_show_loop", loop)
    monkeypatch.setattr(worker, "run_queue_pass", offers)
    monkeypatch.setattr(worker, "run_booking_notification_pass", notifications)
    monkeypatch.setattr(worker, "run_offer_notification_pass", offer_notifications)
    monkeypatch.setattr(worker, "run_room_reminder_pass", reminders)
    def run_loop(factory, *, process_offers, process_notifications):
        process_offers()
        process_notifications()
    loop.side_effect = run_loop
    worker.main()
    loop.assert_called_once()
    assert loop.call_args.args == (worker.SessionLocal,)
    offers.assert_called_once()
    assert offers.call_args.args[0] is worker.SessionLocal
    assert offers.call_args.args[2] is settings
    assert offers.call_args.kwargs["cap_checker"] is worker.has_offer_capacity
    notifications.assert_called_once_with(worker.SessionLocal)
    offer_notifications.assert_called_once_with(worker.SessionLocal)
    reminders.assert_called_once_with(worker.SessionLocal)

    loop.reset_mock()
    settings.waitlist_internal_token = None
    with pytest.raises(RuntimeError, match="WAITLIST_INTERNAL_TOKEN"):
        worker.main()
    loop.assert_not_called()


@pytest.mark.parametrize("value", [None, ""])
def test_offline_migrations_do_not_require_service_credentials(value):
    env = environment()
    for field in TOKENS:
        env.pop(field)
        if value is not None:
            env[field] = value
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "CREATE TABLE" in result.stdout
