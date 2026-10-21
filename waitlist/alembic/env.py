"""Migrate only Waitlist-owned tables using an independent revision history."""

from alembic import context

from app.database import Base, engine
import app.models  # noqa: F401 (register Waitlist-owned tables)

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    # A shared database may contain tables owned by other services. Autogenerate
    # must never propose dropping those tables (including their version tables).
    return type_ != "table" or name in target_metadata.tables


def run_migrations() -> None:
    options = {
        "target_metadata": target_metadata,
        "version_table": "waitlist_alembic_version",
        "include_object": include_object,
        "compare_server_default": True,
    }
    if context.is_offline_mode():
        context.configure(url=engine.url, literal_binds=True, **options)
        with context.begin_transaction():
            context.run_migrations()
    else:
        with engine.connect() as connection:
            context.configure(connection=connection, **options)
            with context.begin_transaction():
                context.run_migrations()


run_migrations()
