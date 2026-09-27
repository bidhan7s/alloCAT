"""Repeatable local campus fixtures: run ``python -m app.seed`` from backend/."""

import argparse
from dataclasses import dataclass

from faker import Faker
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import engine
from app.models import Resource
from app.modules.auth.security import hash_password, verify_password
from app.modules.users.models import User

DEFAULT_SEED = 57
DEMO_PASSWORD = "Allocat demo password 2026!"
# Categories are values on resources, not a separate table (SCRUM-56).
CATEGORIES = (
    ("individual-study", "Individual Study Room", "ROOM", None, ["wi-fi", "desk"]),
    ("group-study", "Group Study Room", "ROOM", None, ["wi-fi", "whiteboard"]),
    ("meeting-rooms", "Meeting Room", "ROOM", None, ["display", "whiteboard"]),
    ("laptops", "Laptop", "EQUIPMENT", "laptop", ["wi-fi", "charger"]),
    ("projectors", "Portable Projector", "EQUIPMENT", "projector", ["hdmi", "carrying case"]),
    ("cameras", "Digital Camera", "EQUIPMENT", "camera", ["tripod", "carrying case"]),
)


@dataclass(frozen=True)
class SeedResult:
    users_created: int
    resources_created: int
    categories: int = len(CATEGORIES)


def generate_data(seed: int = DEFAULT_SEED) -> tuple[list[dict], list[dict]]:
    """Stable natural keys; only fictional descriptive data depends on the seed."""
    fake = Faker("en_US")
    fake.seed_instance(seed)
    users = [
        dict(email=f"demo.{role}{index:02}@example.com", name=fake.name(),
             role=role, status="ACTIVE")
        for role, count in (("student", 20), ("administrator", 2))
        for index in range(1, count + 1)
    ]
    resources = []
    for category, label, kind, equipment_type, features in CATEGORIES:
        for index in range(1, 6):
            resources.append(dict(
                name=f"Demo {label} {index:02}", kind=kind, category=category,
                equipment_type=equipment_type,
                location=(f"Demo Library, Floor {fake.random_int(1, 3)}, Room {100 + index}"
                          if kind == "ROOM" else "Demo Library, Equipment Desk"),
                capacity=(fake.random_element((2, 4, 6, 8)) if kind == "ROOM" else None),
                features=sorted(features + (["accessible"] if index % 2 else [])),
                status=("ACTIVE", "ACTIVE", "MAINTENANCE", "DISABLED", "RETIRED")[index - 1],
            ))
    return users, resources


def seed_database(session: Session, *, seed: int = DEFAULT_SEED,
                  app_env: str = "development") -> SeedResult:
    """Update only reserved demo keys; caller owns the transaction and commit.

    A transaction-scoped lock serializes seeders because resource names are not
    unique in the application schema. Ambiguous existing names abort the run.
    No explicit identities, deletes, or sequence resets are needed.
    """
    if app_env not in {"development", "test"}:
        raise ValueError("Demo seeding requires APP_ENV=development or test")
    session.execute(text("SELECT pg_advisory_xact_lock(570057)"))
    users, resources = generate_data(seed)
    users_created = resources_created = 0
    for values in users:
        user = session.scalar(select(User).where(User.email == values["email"]))
        if user is None:
            user = User(**values, password_hash=hash_password(DEMO_PASSWORD))
            session.add(user)
            users_created += 1
        else:
            for field, value in values.items():
                setattr(user, field, value)
            if not verify_password(user.password_hash, DEMO_PASSWORD):
                user.password_hash = hash_password(DEMO_PASSWORD)
    for values in resources:
        resource = session.execute(
            select(Resource).where(Resource.name == values["name"])
        ).scalar_one_or_none()
        if resource is None:
            session.add(Resource(**values))
            resources_created += 1
        else:
            for field, value in values.items():
                setattr(resource, field, value)
    session.flush()
    return SeedResult(users_created, resources_created)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    if settings.app_env not in {"development", "test"}:
        parser.error("Demo seeding requires APP_ENV=development or test")
    with Session(engine) as session, session.begin():
        result = seed_database(session, seed=args.seed, app_env=settings.app_env)
    print(f"Seed complete: {result.users_created} users and "
          f"{result.resources_created} resources created; "
          f"22 demo users, 30 demo resources, {result.categories} categories ensured.")


if __name__ == "__main__":
    main()
