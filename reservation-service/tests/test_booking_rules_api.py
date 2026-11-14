"""The Waitlist policy read uses actual booking configuration and authentication."""

import os
from unittest.mock import patch

from fastapi.testclient import TestClient


def test_booking_rules_requires_auth_and_exposes_current_limits():
    with patch.dict(os.environ, {"DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused"}):
        from app.main import app
        from app.accounts import CurrentAccount
        from app.auth import get_current_account
        from app.modules.reservations import router

    previous = app.dependency_overrides.copy()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/reservations/booking-rules")
            assert response.status_code == 401
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["WWW-Authenticate"] == "Bearer"
            for role in ("student", "administrator"):
                app.dependency_overrides[get_current_account] = lambda: CurrentAccount(id="17", role=role)
                with patch.object(router.settings, "reservation_max_duration_minutes", 90), \
                        patch.object(router.settings, "reservation_advance_days", 3):
                    response = client.get("/api/v1/reservations/booking-rules")
                assert response.status_code == 200
                assert response.json() == {
                    "minimumDurationMinutes": 15, "maximumDurationMinutes": 90, "advanceDays": 3,
                    "maximumAccountReservations": 2,
                }
                assert response.headers["Cache-Control"] == "no-store"
    finally:
        app.dependency_overrides = previous
