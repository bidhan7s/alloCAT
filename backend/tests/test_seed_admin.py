from unittest.mock import MagicMock, patch

import pytest

from app.modules.auth.seed_admin import seed_first_admin
from app.modules.users.models import User


def test_first_admin_is_normalized_and_hashed():
    db = MagicMock()
    db.scalar.side_effect = [None, None]
    with patch("app.modules.auth.seed_admin.hash_password", return_value="argon2-hash") as hash_fn:
        assert seed_first_admin(db, name=" Admin ", email="ADMIN@example.com", password=" admin passphrase ")
    user = db.add.call_args.args[0]
    assert (user.name, user.email, user.role, user.status) == (
        "Admin", "admin@example.com", "administrator", "ACTIVE"
    )
    assert user.password_hash == "argon2-hash"
    hash_fn.assert_called_once_with(" admin passphrase ")
    db.commit.assert_called_once()


def test_repeated_seed_does_not_change_password():
    db = MagicMock()
    db.scalar.return_value = User(role="administrator", status="ACTIVE")
    assert not seed_first_admin(db, name="Admin", email="admin@example.com", password="long password phrase")
    db.add.assert_not_called()
    db.commit.assert_not_called()


@pytest.mark.parametrize("role,status", [("student", "ACTIVE"), ("administrator", "SUSPENDED")])
def test_seed_does_not_promote_or_reactivate(role, status):
    db = MagicMock()
    db.scalar.return_value = User(role=role, status=status)
    with pytest.raises(ValueError, match="no role or status"):
        seed_first_admin(db, name="Admin", email="admin@example.com", password="long password phrase")
    db.add.assert_not_called()


def test_seed_refuses_second_admin():
    db = MagicMock()
    db.scalar.side_effect = [None, 1]
    with pytest.raises(ValueError, match="already exists"):
        seed_first_admin(db, name="Admin", email="admin@example.com", password="long password phrase")
    db.add.assert_not_called()


@pytest.mark.parametrize("changes", [{"name": " "}, {"email": "invalid"}, {"password": "short"}])
def test_invalid_seed_never_touches_database(changes):
    db = MagicMock()
    data = {"name": "Admin", "email": "admin@example.com", "password": "long password phrase"}
    with pytest.raises(ValueError):
        seed_first_admin(db, **(data | changes))
    db.execute.assert_not_called()
