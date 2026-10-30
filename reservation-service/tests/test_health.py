"""Health HTTP behavior, including isolated real-PostgreSQL readiness."""

import os
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session


class HealthApiTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        }):
            from app.core.db import get_db
            from app.main import app

        self.app = app
        self.get_db = get_db
        self.db = Mock(spec=Session)
        previous_overrides = app.dependency_overrides.copy()
        self.addCleanup(setattr, app, "dependency_overrides", previous_overrides)
        app.dependency_overrides = {get_db: lambda: self.db}
        self.client = self.enterContext(TestClient(app))

    def test_liveness_does_not_acquire_a_database_session(self):
        dependency = Mock(side_effect=AssertionError("Database must not be used"))
        self.app.dependency_overrides[self.get_db] = dependency

        response = self.client.get("/health/live")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        dependency.assert_not_called()

    def test_readiness_accepts_anonymous_requests_when_database_responds(self):
        response = self.client.get("/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})
        self.db.execute.assert_called_once()

    def test_database_failures_return_retryable_503_without_private_details(self):
        for error in (
            OperationalError("SELECT 1", {}, Exception("private connection details")),
            TimeoutError("private pool details"),
        ):
            with self.subTest(error=type(error).__name__):
                self.db.execute.side_effect = error

                response = self.client.get("/health/ready")

                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers["Retry-After"], "5")
                self.assertEqual(response.json(), {"detail": {
                    "code": "DATABASE_NOT_READY",
                    "message": "The Reservation database is unavailable.",
                    "retryable": True,
                }})

    def test_readiness_recovers_after_database_failure(self):
        self.db.execute.side_effect = [TimeoutError("pool unavailable"), None]

        self.assertEqual(self.client.get("/health/ready").status_code, 503)
        self.assertEqual(self.client.get("/health/ready").status_code, 200)

    def test_existing_service_info_is_preserved(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"service": "reservation", "status": "running"})

    @unittest.skipUnless(
        os.environ.get("MIGRATION_TEST_DATABASE_URL"),
        "Requires the isolated PostgreSQL test stack",
    )
    def test_readiness_with_real_postgresql(self):
        engine = create_engine(os.environ["MIGRATION_TEST_DATABASE_URL"])
        self.addCleanup(engine.dispose)

        def real_session():
            with Session(engine) as session:
                yield session

        self.app.dependency_overrides[self.get_db] = real_session

        response = self.client.get("/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})
