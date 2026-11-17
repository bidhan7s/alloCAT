"""Check both Alembic histories in the shared Backend/Waitlist database."""

import os
import sys
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError


ROOT = Path(__file__).resolve().parents[1]
HISTORIES = (
    ("Backend", ROOT / "alembic.ini", "alembic_version"),
    ("Waitlist", ROOT / "waitlist" / "alembic.ini", "waitlist_alembic_version"),
)


def revisions(revisions: tuple[str, ...]) -> str:
    return ", ".join(sorted(revisions)) if revisions else "none"


def main() -> int:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2

    expected = []
    for name, config, version_table in HISTORIES:
        heads = tuple(ScriptDirectory.from_config(Config(str(config))).get_heads())
        expected.append((name, version_table, heads))
    engine = None
    try:
        engine = create_engine(database_url)
        with engine.connect() as connection:
            current = [
                tuple(MigrationContext.configure(
                    connection, opts={"version_table": version_table}
                ).get_current_heads())
                for _, version_table, _ in expected
            ]
    except SQLAlchemyError:
        print("Could not read shared migration histories", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()

    failed = False
    for (name, _, heads), found in zip(expected, current, strict=True):
        if set(heads) != set(found):
            print(
                f"{name} migration history is behind or missing: "
                f"expected {revisions(heads)}; current {revisions(found)}",
                file=sys.stderr,
            )
            failed = True
        else:
            print(f"{name} migration history at {revisions(heads)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
