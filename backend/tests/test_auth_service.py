"""Authentication business rules, isolated from database availability."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.modules.auth import service
from app.modules.auth.validation import LoginData, RegistrationData
from app.modules.users.models import User


def test_registration_hashes_password_before_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    db = MagicMock()
    data = RegistrationData("Student", "student@example.com", " A long passphrase é ")
    hash_password = MagicMock(return_value="salted-argon2-hash")
    add_student = MagicMock(return_value=User(id=1))
    monkeypatch.setattr(service, "hash_password", hash_password)
    monkeypatch.setattr(service.repository, "add_student", add_student)

    assert service.register_student(db, data) is add_student.return_value
    hash_password.assert_called_once_with(data.password)
    add_student.assert_called_once_with(
        db, name=data.name, email=data.email, password_hash="salted-argon2-hash"
    )


@pytest.mark.parametrize("constraint", ["uq_users_email", "ck_users_role"])
def test_registration_rolls_back_and_only_translates_email_conflicts(
    monkeypatch: pytest.MonkeyPatch, constraint: str
) -> None:
    db = MagicMock()
    error = IntegrityError(
        "INSERT", {}, SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint))
    )
    monkeypatch.setattr(service, "hash_password", MagicMock(return_value="hash"))
    monkeypatch.setattr(service.repository, "add_student", MagicMock(side_effect=error))
    with pytest.raises(HTTPException if constraint == "uq_users_email" else IntegrityError) as exc:
        service.register_student(db, RegistrationData("Student", "s@example.com", "passphrase"))
    db.rollback.assert_called_once()
    if constraint == "uq_users_email":
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "EMAIL_ALREADY_REGISTERED"
        assert exc.value.detail["fieldErrors"][0]["field"] == "email"
    else:
        assert exc.value is error


@pytest.mark.parametrize("role", ["student", "administrator"])
def test_active_user_with_correct_password_can_authenticate(
    monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    user = User(id=1, password_hash="stored-hash", role=role, status="ACTIVE")
    monkeypatch.setattr(service.repository, "user_by_email", MagicMock(return_value=user))
    verify = MagicMock(return_value=True)
    monkeypatch.setattr(service, "verify_password", verify)
    assert service.authenticate(MagicMock(), LoginData("s@example.com", " password ")) is user
    verify.assert_called_once_with("stored-hash", " password ")


@pytest.mark.parametrize("case", ["unknown_email", "wrong_password", "suspended"])
def test_invalid_credentials_share_one_error_and_always_verify_password(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    user = None if case == "unknown_email" else User(
        password_hash="stored-hash", status="SUSPENDED" if case == "suspended" else "ACTIVE"
    )
    monkeypatch.setattr(service.repository, "user_by_email", MagicMock(return_value=user))
    verify = MagicMock(return_value=case == "suspended")
    monkeypatch.setattr(service, "verify_password", verify)
    with pytest.raises(HTTPException) as exc:
        service.authenticate(MagicMock(), LoginData("s@example.com", "wrong"))
    assert exc.value.status_code == 401
    assert exc.value.detail == {
        "code": "INVALID_CREDENTIALS",
        "message": "Email or password is incorrect.",
        "fieldErrors": [],
    }
    verify.assert_called_once_with(None if user is None else "stored-hash", "wrong")
