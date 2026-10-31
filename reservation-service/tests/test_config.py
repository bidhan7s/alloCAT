import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.core.config import Settings


WINDOWS_PROCESS_ENV = {
    key: value for key, value in os.environ.items() if key.upper() == "SYSTEMROOT"
}


@patch.dict(os.environ, {}, clear=True)
class SettingsTests(unittest.TestCase):
    def settings(self, **overrides):
        values = {
            "database_url": (
                "postgresql+psycopg://unused:unused@localhost/unused"
            ),
            **overrides,
        }
        return Settings(_env_file=None, **values)

    def test_backend_defaults(self):
        settings = self.settings()

        self.assertEqual(
            str(settings.backend_api_url),
            "http://localhost:8000/",
        )
        self.assertEqual(settings.backend_timeout_seconds, 2.0)

    def test_backend_settings_from_environment(self):
        with patch.dict(os.environ, {
            "BACKEND_API_URL": "http://backend:8000",
            "BACKEND_TIMEOUT_SECONDS": "5",
        }):
            settings = self.settings()

        self.assertEqual(
            str(settings.backend_api_url),
            "http://backend:8000/",
        )
        self.assertEqual(settings.backend_timeout_seconds, 5.0)

    def test_invalid_backend_settings_are_rejected(self):
        cases = [
            {"backend_api_url": "not-a-url"},
            {"backend_api_url": "ftp://backend"},
            {"backend_api_url": "http://backend:8000/api/v1"},
            {"backend_api_url": "http://backend:8000?debug=true"},
            {"backend_api_url": "http://backend:8000?"},
            {"backend_api_url": "http://backend:8000#api"},
            {"backend_api_url": "http://backend:8000#"},
            {"backend_api_url": "http://unused@backend:8000"},
            {"backend_api_url": "http://unused:unused@backend:8000"},
            {"backend_timeout_seconds": 0},
            {"backend_timeout_seconds": -1},
            {"backend_timeout_seconds": 31},
        ]

        for values in cases:
            with self.subTest(values=values):
                with self.assertRaises(ValidationError):
                    self.settings(**values)

    def test_backend_origins_allow_native_docker_https_and_ipv6(self):
        for origin in (
            "http://localhost:8000", "http://backend:8000/",
            "https://backend.example.test", "http://[::1]:8000",
        ):
            with self.subTest(origin=origin):
                self.assertEqual(
                    str(self.settings(backend_api_url=origin).backend_api_url),
                    origin.rstrip("/") + "/",
                )

    def test_supported_database_addresses_preserve_connection_options(self):
        for url in (
            "postgresql+psycopg://unused:unused@localhost/allocat_reservations",
            "postgresql+psycopg://unused:unused@reservation-db:5432/allocat_reservations",
            "postgresql+psycopg://unused:p%40ss@[::1]:5432/allocat_reservations?sslmode=require&connect_timeout=3",
        ):
            with self.subTest(url=url):
                self.assertEqual(str(self.settings(database_url=url).database_url), url)

    def test_unsupported_or_incomplete_database_addresses_are_rejected(self):
        for url in (
            "not-a-url",
            "sqlite:///reservations.db",
            "postgresql://unused:unused@localhost/reservations",
            "postgresql+psycopg2://unused:unused@localhost/reservations",
            "postgresql+asyncpg://unused:unused@localhost/reservations",
            "postgresql+psycopg://unused:unused@/reservations",
            "postgresql+psycopg://unused:unused@localhost",
            "postgresql+psycopg://unused:unused@localhost/",
            "postgresql+psycopg://unused:unused@db1:5432,db2:5432/reservations",
            "postgresql+psycopg://unused:unused@localhost/reservations#fragment",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValidationError) as error:
                    self.settings(database_url=url)
                self.assertEqual(error.exception.errors()[0]["loc"], ("database_url",))

    def test_booking_limits_and_timeout_boundaries_are_preserved(self):
        self.settings(
            backend_timeout_seconds=30,
            reservation_max_duration_minutes=15,
            reservation_advance_days=1,
        )
        for values in (
            {"reservation_max_duration_minutes": 14},
            {"reservation_advance_days": 0},
            {"backend_timeout_seconds": float("nan")},
            {"backend_timeout_seconds": float("inf")},
        ):
            with self.subTest(values=values):
                with self.assertRaises(ValidationError):
                    self.settings(**values)

    def test_invalid_environment_stops_application_import_with_clear_errors(self):
        cases = (
            ({"BACKEND_API_URL": "http://backend:8000/api/v1"}, "backend_api_url", "backend origin"),
            ({"DATABASE_URL": "postgresql://unused:unused@localhost/reservations"},
             "database_url", "psycopg driver"),
        )
        for overrides, field, message in cases:
            with self.subTest(field=field):
                result = subprocess.run(
                    [sys.executable, "-c", "import app.main"],
                    env={
                        **os.environ,
                        **WINDOWS_PROCESS_ENV,
                        "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
                        **overrides,
                    },
                    capture_output=True, text=True, timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ValidationError", result.stderr)
                self.assertIn(field, result.stderr)
                self.assertIn(message, result.stderr)
