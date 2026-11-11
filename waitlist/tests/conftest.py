"""Shared test configuration; real startup and authentication stay enabled."""

from collections.abc import Iterator

import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def internal_service_test_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("WAITLIST_INTERNAL_TOKEN", "waitlist-test-only-" + "a" * 32)
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()
