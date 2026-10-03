"""Public account creation cannot select an administrator role."""

from unittest.mock import Mock

from sqlalchemy.orm import Session

from app.modules.auth import repository, service
from app.modules.auth.validation import RegistrationData


def test_repository_explicitly_assigns_active_student() -> None:
    db = Mock(spec=Session)
    user = repository.add_student(
        db, name="Student", email="student@example.com", password_hash="test-hash"
    )

    assert (user.role, user.status) == ("student", "ACTIVE")
    assert (user.name, user.email, user.password_hash) == (
        "Student", "student@example.com", "test-hash"
    )
    db.add.assert_called_once_with(user)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(user)


def test_registration_service_passes_only_account_fields(monkeypatch) -> None:
    db = Mock(spec=Session)
    hash_password = Mock(return_value="argon2-hash")
    add_student = Mock()
    monkeypatch.setattr(service, "hash_password", hash_password)
    monkeypatch.setattr(repository, "add_student", add_student)
    data = RegistrationData("Student", "student@example.com", "long student passphrase")

    assert service.register_student(db, data) is add_student.return_value
    hash_password.assert_called_once_with(data.password)
    add_student.assert_called_once_with(
        db, name=data.name, email=data.email, password_hash="argon2-hash"
    )
