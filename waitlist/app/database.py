from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Metadata for tables owned by the Waitlist service."""


engine: Engine = create_engine(get_settings().database_url, pool_pre_ping=True)


def check_database() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
