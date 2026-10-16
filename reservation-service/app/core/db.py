from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import Settings


class Base(DeclarativeBase):
    """Base for the Reservation service's database models."""


settings = Settings()
# Connections are opened when needed, rather than when the engine is created.
engine = create_engine(str(settings.database_url), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


def get_db() -> Generator[Session, None, None]:
    """Provide a session and close it after the request, rolling back unsaved work."""
    with SessionLocal() as session:
        yield session
