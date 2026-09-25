"""Registration and credential verification rules."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.auth import repository
from app.modules.auth.errors import auth_error, field_error
from app.modules.auth.security import hash_password, verify_password
from app.modules.auth.validation import LoginData, RegistrationData
from app.modules.users.models import User


def register_student(db: Session, data: RegistrationData) -> User:
    password_hash = hash_password(data.password)
    try:
        return repository.add_student(
            db, name=data.name, email=data.email, password_hash=password_hash
        )
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_users_email":
            message = "An account with this email already exists. Please sign in."
            raise auth_error(
                409,
                "EMAIL_ALREADY_REGISTERED",
                message,
                [field_error("email", "ALREADY_REGISTERED", message)],
            ) from exc
        raise


def authenticate(db: Session, data: LoginData) -> User:
    user = repository.user_by_email(db, data.email)
    password_hash = user.password_hash if user is not None else None
    password_is_valid = verify_password(password_hash, data.password)
    if user is None or not password_is_valid or user.status != "ACTIVE":
        raise auth_error(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")
    return user
