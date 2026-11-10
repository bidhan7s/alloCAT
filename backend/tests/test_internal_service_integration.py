"""Read real current account/resource state from an isolated migrated schema."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import settings
from app.core.db import get_db
from app.models.resource import Resource
from app.modules.users.models import User


def test_internal_reads_reflect_account_and_inventory_changes(
    db, make_user, make_resource, monkeypatch: pytest.MonkeyPatch,
):
    token = "isolated-internal-read-test-" + "a" * 32
    monkeypatch.setattr(settings, "backend_internal_token", SecretStr(token))
    user_id, resource_id = make_user(), make_resource()
    app = FastAPI()
    app.include_router(api_router)

    def sessions():
        with Session(db) as session:
            yield session

    app.dependency_overrides[get_db] = sessions
    headers = {"Authorization": f"Service {token}"}
    with TestClient(app) as client:
        account_path = f"/api/v1/internal/users/{user_id}"
        resource_path = f"/api/v1/internal/resources/{resource_id}"
        assert client.get(account_path, headers=headers).json() == {
            "id": str(user_id), "role": "student", "status": "ACTIVE",
        }
        assert client.get(resource_path, headers=headers).json()["status"] == "ACTIVE"
        with Session(db) as session:
            user = session.get(User, user_id)
            user.status = "SUSPENDED"
            user.role = "administrator"
            session.get(Resource, resource_id).status = "MAINTENANCE"
            session.commit()
        assert client.get(account_path, headers=headers).json() == {
            "id": str(user_id), "role": "administrator", "status": "SUSPENDED",
        }
        assert client.get(resource_path, headers=headers).json()["status"] == "MAINTENANCE"
        with Session(db) as session:
            session.delete(session.get(User, user_id))
            session.commit()
        assert client.get(account_path, headers=headers).status_code == 404
