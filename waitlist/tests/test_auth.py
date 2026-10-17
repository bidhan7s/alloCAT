import asyncio

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import CurrentStudent, fetch_current_student
from app.config import Settings
from app.main import app


ASYNC_CLIENT_CLASS = httpx.AsyncClient


def run_fetch(
    token: str,
    handler: httpx.MockTransport,
    settings: Settings | None = None,
) -> CurrentStudent:
    async def fetch() -> CurrentStudent:
        async with httpx.AsyncClient(transport=handler) as client:
            return await fetch_current_student(
                token,
                client,
                settings or Settings(_env_file=None),
            )

    return asyncio.run(fetch())


def test_forwards_token_to_backend_and_returns_student() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://localhost:8000/api/v1/users/me"
        assert request.headers["Authorization"] == "Bearer existing-token"
        return httpx.Response(200, json={"id": "17", "role": "student"})

    student = run_fetch("existing-token", httpx.MockTransport(handler))

    assert student == CurrentStudent(id="17", role="student")


def test_backend_rejecting_token_maps_to_unauthorized() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(401))

    with pytest.raises(HTTPException) as error:
        run_fetch("expired-token", transport)

    assert error.value.status_code == 401
    assert error.value.detail["code"] == "INVALID_OR_INACTIVE_ACCOUNT"


def test_non_student_role_maps_to_forbidden() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"id": "17", "role": "administrator"})
    )

    with pytest.raises(HTTPException) as error:
        run_fetch("admin-token", transport)

    assert error.value.status_code == 403
    assert error.value.detail["code"] == "STUDENT_ROLE_REQUIRED"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, json={"id": "17"}),
        httpx.Response(200, json=[]),
    ],
)
def test_unavailable_or_unusable_backend_response_is_retryable(response: httpx.Response) -> None:
    with pytest.raises(HTTPException) as error:
        run_fetch("existing-token", httpx.MockTransport(lambda request: response))

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ACCOUNT_CHECK_UNAVAILABLE"
    assert error.value.detail["retryable"] is True
    assert error.value.headers["Retry-After"] == "5"


def test_backend_network_error_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("backend unavailable", request=request)

    with pytest.raises(HTTPException) as error:
        run_fetch("existing-token", httpx.MockTransport(handler))

    assert error.value.status_code == 503
    assert error.value.detail["retryable"] is True


def test_waitlist_identity_requires_bearer_token() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/waitlist/me")

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_waitlist_identity_checks_token_with_backend(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://backend:8000/api/v1/users/me"
        assert request.headers["Authorization"] == "Bearer student-token"
        return httpx.Response(200, json={"id": "17", "role": "student"})

    transport = httpx.MockTransport(handler)
    settings = Settings(
        _env_file=None,
        backend_api_url="http://backend:8000",
        backend_timeout_seconds=1,
    )
    monkeypatch.setattr("app.auth.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.auth.httpx.AsyncClient",
        lambda **kwargs: ASYNC_CLIENT_CLASS(transport=transport, **kwargs),
    )

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/waitlist/me",
            headers={"Authorization": "Bearer student-token"},
        )

    assert response.status_code == 200
    assert response.json() == {"id": "17", "role": "student"}
