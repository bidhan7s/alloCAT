"""Resource contract and migration lifecycle checks on isolated PostgreSQL schemas."""

import os
from datetime import datetime, timezone
from uuid import uuid4

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
import pytest
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models import Resource
from test_reservation_model import _alembic


@pytest.fixture(scope="module")
def catalog_db():
    database_url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MIGRATION_TEST_DATABASE_URL to run PostgreSQL migration checks")
    schema = f"test_catalog_{uuid4().hex}"
    admin = create_engine(database_url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    migration_url = url.render_as_string(hide_password=False)
    try:
        _alembic(migration_url, "upgrade", "head")
        yield engine
        _alembic(migration_url, "downgrade", "0003_resource_catalog")
        # Resource triggers must still work after reservation tables are removed.
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO resources (name, kind, category, location, capacity) "
                              "VALUES ('Before', 'ROOM', 'study', 'Library', 4)"))
            conn.execute(text("UPDATE resources SET name = 'After'"))
        _alembic(migration_url, "downgrade", "0002_users")
        with engine.connect() as conn:
            assert "resources" not in inspect(conn).get_table_names()
            assert "users" in inspect(conn).get_table_names()
            for signature in ("set_resources_updated_at()", "resource_features_valid(text[])"):
                assert conn.scalar(text("SELECT to_regprocedure(:signature)"),
                                   {"signature": signature}) is None
        _alembic(migration_url, "upgrade", "head")
        _alembic(migration_url, "downgrade", "base")
        _alembic(migration_url, "upgrade", "head")
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def _room(**changes):
    values = dict(name="Study room", kind="ROOM", category="study", location="Library", capacity=4)
    values.update(changes)
    return Resource(**values)


def test_resource_migration_matches_metadata(catalog_db):
    metadata = MetaData()
    Resource.__table__.to_metadata(metadata)
    with catalog_db.connect() as conn:
        context = MigrationContext.configure(conn, opts={
            "compare_server_default": True,
            "include_name": lambda name, type_, parents: type_ != "table" or name == "resources",
        })
        assert compare_metadata(context, metadata) == []
        inspector = inspect(conn)
        columns = {column["name"]: column for column in inspector.get_columns("resources")}
        assert set(columns) == {"id", "name", "kind", "category", "equipment_type", "location",
                                "capacity", "features", "status", "created_at", "updated_at"}
        assert columns["id"]["identity"]["always"] is True
        assert columns["name"]["type"].length == columns["location"]["type"].length == 120
        indexes = {index["name"]: index for index in inspector.get_indexes("resources")}
        assert indexes["ix_resources_category_status"]["column_names"] == ["category", "status"]
        assert indexes["ix_resources_equipment_type_status"]["column_names"] == [
            "equipment_type", "status"
        ]
        assert indexes["ix_resources_features"]["dialect_options"]["postgresql_using"] == "gin"
        assert "ROOM" in indexes["ix_resources_room_capacity"]["dialect_options"]["postgresql_where"]
        assert not {"categories", "features", "resource_features"}.intersection(
            inspector.get_table_names()
        )
        checks = {check["name"] for check in inspector.get_check_constraints("resources")}
        assert checks == {constraint.name for constraint in Resource.__table__.constraints
                          if constraint.__class__.__name__ == "CheckConstraint"}


def test_defaults_and_mutable_feature_array(catalog_db):
    with Session(catalog_db) as session:
        room = _room()
        equipment = Resource(name="Camera", kind="EQUIPMENT", category="cameras",
                             equipment_type="camera", location="Desk", features=["tripod"])
        session.add_all([room, equipment])
        session.flush()
        assert room.id > 0 and equipment.id > 0
        assert room.status == "ACTIVE" and room.features == []
        assert room.created_at.tzinfo is not None
        assert equipment.capacity is None
        room.features.append("whiteboard")
        session.flush()
        session.expire(room)
        assert room.features == ["whiteboard"]
        session.rollback()


@pytest.mark.parametrize("status", ["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"])
def test_allowed_statuses(catalog_db, status):
    with Session(catalog_db) as session:
        session.add(_room(status=status))
        session.flush()
        session.rollback()


def test_timestamp_trigger_on_direct_sql(catalog_db):
    with Session(catalog_db) as session:
        row = _room(updated_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
        session.add(row)
        session.flush()
        created_at = row.created_at
        session.execute(text("UPDATE resources SET name = 'Changed' WHERE id = :id"), {"id": row.id})
        session.refresh(row)
        assert row.updated_at.year > 2000 and row.created_at == created_at
        session.rollback()


@pytest.mark.parametrize("changes", [
    {"capacity": None}, {"capacity": 0}, {"capacity": -1},
    {"kind": "EQUIPMENT", "equipment_type": "camera", "capacity": 2},
    {"kind": "EQUIPMENT", "capacity": None},
    {"kind": "EQUIPMENT", "capacity": None, "equipment_type": " "},
    {"equipment_type": "camera"}, {"kind": "room"}, {"kind": "vehicle"},
    {"status": "active"}, {"status": "operational"}, {"status": "out_of_service"},
    {"name": " "}, {"category": ""}, {"location": " "},
    {"features": [None]}, {"features": ["Wi-Fi"]}, {"features": [" wi-fi "]},
    {"features": [""]}, {"features": [["wi-fi"]]},
])
def test_invalid_resources_rejected(catalog_db, changes):
    with Session(catalog_db) as session:
        session.add(_room(**changes))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


@pytest.mark.parametrize("column", ["name", "kind", "category", "location", "features",
                                    "status", "created_at"])
def test_required_resource_columns(catalog_db, column):
    with Session(catalog_db) as session:
        room = _room()
        session.add(room)
        session.flush()
        with pytest.raises(IntegrityError):
            session.execute(text(f"UPDATE resources SET {column} = NULL WHERE id = :id"),
                            {"id": room.id})
        session.rollback()


@pytest.mark.parametrize("column, length", [("name", 120), ("location", 120), ("category", 40)])
def test_string_length_limits(catalog_db, column, length):
    with Session(catalog_db) as session:
        session.add(_room(**{column: "x" * (length + 1)}))
        with pytest.raises(DBAPIError):
            session.flush()
        session.rollback()


def test_identity_cannot_be_supplied(catalog_db):
    with Session(catalog_db) as session:
        session.add(_room(id=100000))
        with pytest.raises(DBAPIError):
            session.flush()
        session.rollback()
