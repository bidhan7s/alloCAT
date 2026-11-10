"""Exercise SCRUM-86's service dependency without implementing its queue logic."""

from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import get_current_student
from app.config import Settings, get_settings
from app.internal_auth import require_reservation_service

TOKEN = "waitlist-service-credential-test-" + "a" * 32
BACKEND_TOKEN = "backend-service-credential-test-" + "b" * 32


@pytest.fixture
def api():
    app = FastAPI()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, internal_token=TOKEN)

    @app.post("/internal", dependencies=[Depends(require_reservation_service)])
    def protected_operation():
        return {"accepted": True}

    @app.get("/public")
    def public_student(_student: Annotated[object, Depends(get_current_student)]):
        return {"accepted": True}

    with TestClient(app) as client:
        yield client, app


def test_reservation_credential_authorizes_the_internal_dependency(api):
    client, _ = api
    assert client.post("/internal", headers={"Authorization": f"Service {TOKEN}"}).status_code == 200


@pytest.mark.parametrize("authorization", [
    None, "Bearer human-jwt", f"Bearer {TOKEN}", f"Service {BACKEND_TOKEN}", "Service",
    f"Service  {TOKEN}", f"Service {TOKEN} extra",
])
def test_wrong_credentials_and_human_tokens_are_rejected(api, authorization):
    client, _ = api
    response = client.post("/internal", headers=(
        {} if authorization is None else {"Authorization": authorization}
    ))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Service"
    assert response.headers["cache-control"] == "no-store"
    assert TOKEN not in response.text


def test_duplicate_authorization_is_rejected(api):
    client, _ = api
    response = client.post("/internal", headers=[
        ("Authorization", f"Service {TOKEN}"), ("Authorization", f"Service {TOKEN}"),
    ])
    assert response.status_code == 401


def test_missing_server_configuration_fails_closed(api):
    client, app = api
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, internal_token="")
    response = client.post("/internal", headers={"Authorization": f"Service {TOKEN}"})
    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json()["detail"]["retryable"] is True


def test_service_scheme_does_not_grant_public_student_access(api):
    client, _ = api
    assert client.get("/public", headers={"Authorization": f"Service {TOKEN}"}).status_code == 401


@pytest.mark.parametrize("value", ["short", "x" * 129, "x" * 40 + ".jwt", "x" * 40 + " "])
def test_invalid_configuration_is_redacted(value):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, internal_token=value)
    assert value not in str(error.value)


def test_service_secret_is_not_serialized():
    settings = Settings(_env_file=None, internal_token=TOKEN)
    assert TOKEN not in repr(settings)
    assert TOKEN not in settings.model_dump_json()
