import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.core.config import Settings


@patch.dict(os.environ, {}, clear=True)
class SettingsTests(unittest.TestCase):
    def settings(self, **overrides):
        return Settings(
            _env_file=None,
            database_url=(
                "postgresql+psycopg://unused:unused@localhost/unused"
            ),
            **overrides,
        )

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
            {"backend_timeout_seconds": 0},
            {"backend_timeout_seconds": -1},
            {"backend_timeout_seconds": 31},
        ]

        for values in cases:
            with self.subTest(values=values):
                with self.assertRaises(ValidationError):
                    self.settings(**values)