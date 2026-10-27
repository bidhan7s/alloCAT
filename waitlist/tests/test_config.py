import pytest
from pydantic import ValidationError

from app.config import Settings


def test_settings_accept_valid_postgres_url_and_backend_origin() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pass@db:5432/allocat",
        backend_api_url="http://backend:8000/",
        backend_timeout_seconds=3,
    )

    assert settings.database_url.endswith("/allocat")
    assert settings.backend_api_url == "http://backend:8000"
    assert settings.backend_timeout_seconds == 3


@pytest.mark.parametrize(
    "database_url",
    [
        "not a url",
        "sqlite:///waitlist.db",
        "postgresql+psycopg://localhost",
    ],
)
def test_settings_reject_invalid_database_url(database_url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=database_url)


@pytest.mark.parametrize(
    "backend_api_url",
    [
        "backend:8000",
        "ftp://backend:8000",
        "http://backend:8000/api",
        "http://backend:8000?debug=true",
    ],
)
def test_settings_reject_invalid_backend_origin(backend_api_url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, backend_api_url=backend_api_url)


@pytest.mark.parametrize("timeout", [0, -1, 31])
def test_settings_reject_out_of_range_backend_timeout(timeout: float) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, backend_timeout_seconds=timeout)


@pytest.mark.parametrize("origin", ["reservation:8002", "http://reservation:8002/api", "ftp://test"])
def test_settings_reject_invalid_reservation_origin(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, reservation_api_url=origin)


@pytest.mark.parametrize("timeout", [0, -1, 31])
def test_settings_reject_invalid_reservation_timeout(timeout):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, reservation_timeout_seconds=timeout)
