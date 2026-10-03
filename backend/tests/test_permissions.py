import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.modules.auth.dependencies import (
    CurrentUser,
    Role,
    get_current_user,
    require_administrator,
    require_roles,
    require_student,
)
from app.modules.users.models import User


def make_app() -> FastAPI:
    app = FastAPI()

    @app.get("/protected")
    def protected(user: CurrentUser) -> dict[str, str]:
        return {"id": str(user.id)}

    @app.get("/admin")
    def admin(user: User = Depends(require_administrator)) -> dict[str, str]:
        return {"id": str(user.id)}

    @app.get("/student")
    def student(user: User = Depends(require_student)) -> dict[str, str]:
        return {"id": str(user.id)}

    @app.get("/either")
    def either(
        user: User = Depends(require_roles(Role.STUDENT, Role.ADMINISTRATOR)),
    ) -> dict[str, str]:
        return {"id": str(user.id)}

    return app


def test_missing_authentication_is_unauthorized() -> None:
    with TestClient(make_app()) as client:
        response = client.get("/protected")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"


def test_authenticated_student_cannot_use_admin_route() -> None:
    app = make_app()
    app.dependency_overrides[get_current_user] = lambda: User(id=42, role=Role.STUDENT)
    with TestClient(app) as client:
        assert client.get("/protected").json() == {"id": "42"}
        assert client.get("/student").status_code == 200
        assert client.get("/either").status_code == 200
        response = client.get("/admin")
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "FORBIDDEN"


def test_authenticated_administrator_cannot_use_student_only_route() -> None:
    app = make_app()
    app.dependency_overrides[get_current_user] = lambda: User(id=7, role=Role.ADMINISTRATOR)
    with TestClient(app) as client:
        assert client.get("/admin").json() == {"id": "7"}
        assert client.get("/either").status_code == 200
        response = client.get("/student")
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "FORBIDDEN"


def test_unrecognized_database_role_is_forbidden() -> None:
    app = make_app()
    app.dependency_overrides[get_current_user] = lambda: User(id=8, role="unexpected")
    with TestClient(app) as client:
        assert client.get("/admin").status_code == 403
        assert client.get("/either").status_code == 403


def test_require_roles_rejects_empty_allowlist() -> None:
    try:
        require_roles()
    except ValueError:
        pass
    else:
        raise AssertionError("an empty role allowlist must not create an accessible route")


@pytest.mark.parametrize("allowed_roles", [
    (Role.STUDENT,),
    (Role.ADMINISTRATOR,),
    (Role.STUDENT, Role.ADMINISTRATOR),
])
@pytest.mark.parametrize("role", ["student", "administrator", "unknown"])
def test_role_allowlist_returns_same_user_or_forbids(allowed_roles, role) -> None:
    user = User(id=42, role=role, status="ACTIVE")
    check_role = require_roles(*allowed_roles)
    if role in allowed_roles:
        assert check_role(user) is user
    else:
        with pytest.raises(HTTPException) as error:
            check_role(user)
        assert error.value.status_code == 403
        assert error.value.detail["code"] == "FORBIDDEN"
