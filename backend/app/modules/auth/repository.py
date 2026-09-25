"""Database access for authentication."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.users.models import User


def user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def user_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def add_student(db: Session, *, name: str, email: str, password_hash: str) -> User:
    user = User(
        name=name,
        email=email,
        password_hash=password_hash,
        role="student",
        status="ACTIVE",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
