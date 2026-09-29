"""Manual, trusted first-administrator provisioning; never called by the web API."""

import argparse
from getpass import getpass

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.auth.security import hash_password
from app.modules.users.models import User


def seed_first_admin(db: Session, *, name: str, email: str, password: str) -> bool:
    name = name.strip()
    if not name or len(name) > 100:
        raise ValueError("Name must contain 1–100 characters.")
    try:
        email = validate_email(email.strip().lower(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise ValueError("Enter a valid email address.") from exc
    if len(email) > 254:
        raise ValueError("Email must be 254 characters or fewer.")
    if not 15 <= len(password) <= 128:
        raise ValueError("Password must contain 15–128 characters.")

    # Serialize concurrent runs of this command within the PostgreSQL transaction.
    db.execute(text("SELECT pg_advisory_xact_lock(7150015)"))
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        if existing.role == "administrator" and existing.status == "ACTIVE":
            return False  # Repeat runs never reset an administrator's credentials.
        raise ValueError("Email already belongs to an account; no role or status was changed.")
    if db.scalar(select(User.id).where(User.role == "administrator").limit(1)) is not None:
        raise ValueError("An administrator already exists. This command only seeds the first admin.")
    db.add(User(name=name, email=email, password_hash=hash_password(password),
                role="administrator", status="ACTIVE"))
    db.commit()
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first Allocat administrator.")
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass("Admin password (15–128 characters): ")
    if password != getpass("Confirm admin password: "):
        parser.exit(1, "Passwords do not match.\n")
    try:
        with SessionLocal() as db:
            created = seed_first_admin(db, name=args.name, email=args.email, password=password)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print("First administrator created." if created else "Administrator already exists; unchanged.")


if __name__ == "__main__":
    main()
