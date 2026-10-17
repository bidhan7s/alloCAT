from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app


def test_liveness_does_not_require_database() -> None:
    with TestClient(app) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_returns_success_when_database_is_available(monkeypatch) -> None:
    monkeypatch.setattr("app.health.check_database", lambda: None)

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_readiness_returns_retryable_error_when_database_is_unavailable(monkeypatch) -> None:
    def unavailable() -> None:
        raise OperationalError("SELECT 1", {}, RuntimeError("database unavailable"))

    monkeypatch.setattr("app.health.check_database", unavailable)

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "DATABASE_NOT_READY"
    assert response.json()["detail"]["retryable"] is True
    assert response.headers["Retry-After"] == "5"
