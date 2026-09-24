"""Catalog constraints and full migration lifecycle on isolated PostgreSQL schemas."""

import os
from datetime import datetime, timezone
from uuid import uuid4

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
import pytest
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Category, Feature, Resource, resource_features
from test_reservation_model import _alembic

TABLES = ("categories", "features", "resources", "resource_features")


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
        # Downgrade reservations alone: catalog triggers must remain usable.
        _alembic(migration_url, "downgrade", "0003_resource_catalog")
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO features (slug, name) VALUES ('retained', 'Before')"))
            conn.execute(text("UPDATE features SET name = 'After' WHERE slug = 'retained'"))
        _alembic(migration_url, "downgrade", "0002_users")
        with engine.connect() as conn:
            assert not set(TABLES).intersection(inspect(conn).get_table_names())
            assert "users" in inspect(conn).get_table_names()
            assert conn.scalar(text("SELECT to_regprocedure('set_catalog_updated_at()')")) is None
        _alembic(migration_url, "upgrade", "head")
        _alembic(migration_url, "downgrade", "base")
        _alembic(migration_url, "upgrade", "head")
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def test_catalog_migration_matches_metadata(catalog_db):
    metadata = MetaData()
    for model in (Category, Feature, Resource):
        model.__table__.to_metadata(metadata)
    resource_features.to_metadata(metadata)
    with catalog_db.connect() as conn:
        context = MigrationContext.configure(conn, opts={
            "compare_server_default": True,
            "include_name": lambda name, type_, parents: type_ != "table" or name in TABLES,
        })
        assert compare_metadata(context, metadata) == []
        indexes = {index["name"]: index for index in inspect(conn).get_indexes("resources")}
        assert indexes["ix_resources_category_status"]["column_names"] == [
            "category_id", "operational_status"
        ]
        assert "room" in indexes["ix_resources_room_capacity"]["dialect_options"][
            "postgresql_where"
        ]


def _room(**changes):
    values = dict(code=uuid4().hex[:30], name="Study room", kind="room",
                  location="Library", capacity=4)
    values.update(changes)
    return Resource(**values)


def test_relationships_defaults_and_identity(catalog_db):
    with Session(catalog_db) as session:
        category = Category(slug=uuid4().hex, name="Study rooms", kind="room")
        feature = Feature(slug=uuid4().hex, name="Whiteboard")
        room = _room(category=category, features=[feature])
        equipment = Resource(code=uuid4().hex[:30], name="Camera", kind="equipment",
                             location="Desk", category=Category(
                                 slug=uuid4().hex, name="Cameras", kind="equipment"))
        session.add_all([room, equipment])
        session.flush()
        room_id = room.id
        assert room_id > 0 and feature.id > 0 and category.id > 0
        assert room.operational_status == "operational"
        assert room.created_at.tzinfo is not None
        assert equipment.capacity is None
        session.expire_all()
        loaded = session.get(Resource, room_id)
        assert loaded.category.resources == [loaded]
        assert loaded.features[0].resources == [loaded]
        session.rollback()


@pytest.mark.parametrize("table", ["categories", "resources", "features"])
def test_timestamp_trigger_on_direct_sql(catalog_db, table):
    with Session(catalog_db) as session:
        category = Category(slug=uuid4().hex, name="Rooms", kind="room")
        row = {"categories": category,
               "resources": _room(category=category),
               "features": Feature(slug=uuid4().hex, name="Wi-Fi")}[table]
        row.updated_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        session.add(row)
        session.flush()
        created_at = row.created_at
        session.execute(text(f"UPDATE {table} SET name = 'Changed' WHERE id = :id"),
                        {"id": row.id})
        session.refresh(row)
        assert row.updated_at.year > 2000
        assert row.created_at == created_at
        session.rollback()


@pytest.mark.parametrize("changes, constraint", [
    ({"capacity": None}, "ck_resources_capacity"),
    ({"capacity": 0}, "ck_resources_capacity"),
    ({"capacity": -1}, "ck_resources_capacity"),
    ({"kind": "equipment", "capacity": 2}, "ck_resources_capacity"),
    ({"kind": "equipment", "capacity": None}, "fk_resources_category_kind"),
    # An unknown kind violates both checks; PostgreSQL checks capacity first.
    ({"kind": "vehicle"}, "ck_resources_capacity"),
    ({"operational_status": "available"}, "ck_resources_operational_status"),
    ({"category_id": -1}, "fk_resources_category_kind"),
])
def test_invalid_resources_rejected(catalog_db, changes, constraint):
    with Session(catalog_db) as session:
        category = Category(slug=uuid4().hex, name="Rooms", kind="room")
        session.add(category)
        session.flush()
        fields = dict(category_id=category.id)
        fields.update(changes)
        session.add(_room(**fields))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == constraint
        session.rollback()


@pytest.mark.parametrize("model, field, constraint", [
    (Category, "slug", "uq_categories_slug"),
    (Feature, "slug", "uq_features_slug"),
    (Resource, "code", "uq_resources_code"),
])
def test_unique_catalog_keys(catalog_db, model, field, constraint):
    with Session(catalog_db) as session:
        if model is Resource:
            category = Category(slug=uuid4().hex, name="Rooms", kind="room")
            rows = [_room(category=category), _room(category=category)]
        else:
            fields = dict(name="Label", slug=uuid4().hex)
            if model is Category:
                fields["kind"] = "room"
            rows = [model(**fields), model(**fields)]
        setattr(rows[1], field, getattr(rows[0], field))
        session.add_all(rows)
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == constraint
        session.rollback()


def test_category_delete_and_kind_update_restricted(catalog_db):
    with Session(catalog_db) as session:
        room = _room(category=Category(slug=uuid4().hex, name="Rooms", kind="room"))
        session.add(room)
        session.flush()
        for statement in ("DELETE FROM categories WHERE id = :id",
                          "UPDATE categories SET kind = 'equipment' WHERE id = :id"):
            with pytest.raises(IntegrityError), session.begin_nested():
                session.execute(text(statement), {"id": room.category_id})
        session.rollback()


def test_feature_links_constraints_and_cleanup(catalog_db):
    with Session(catalog_db) as session:
        room = _room(category=Category(slug=uuid4().hex, name="Rooms", kind="room"),
                     features=[Feature(slug=uuid4().hex, name="Whiteboard")])
        session.add(room)
        session.flush()
        feature_id = room.features[0].id
        for resource_id, linked_feature_id in ((room.id, feature_id), (-1, feature_id),
                                               (room.id, -1)):
            with pytest.raises(IntegrityError), session.begin_nested():
                session.execute(resource_features.insert().values(
                    resource_id=resource_id, feature_id=linked_feature_id))
        session.execute(text("DELETE FROM resources WHERE id = :id"), {"id": room.id})
        assert session.execute(resource_features.select()).first() is None
        assert session.get(Feature, feature_id) is not None
        session.rollback()


@pytest.mark.parametrize("column", ["code", "category_id", "kind", "name", "location",
                                    "operational_status", "created_at"])
def test_required_resource_columns(catalog_db, column):
    with Session(catalog_db) as session:
        room = _room(category=Category(slug=uuid4().hex, name="Rooms", kind="room"))
        session.add(room)
        session.flush()
        with pytest.raises(IntegrityError):
            session.execute(text(f"UPDATE resources SET {column} = NULL WHERE id = :id"),
                            {"id": room.id})
        session.rollback()


def test_invalid_category_kind(catalog_db):
    with Session(catalog_db) as session:
        session.add(Category(slug=uuid4().hex, name="Invalid", kind="vehicle"))
        with pytest.raises(IntegrityError) as error:
            session.flush()
        assert error.value.orig.diag.constraint_name == "ck_categories_kind"
        session.rollback()


def test_deleting_feature_only_removes_links(catalog_db):
    with Session(catalog_db) as session:
        room = _room(category=Category(slug=uuid4().hex, name="Rooms", kind="room"),
                     features=[Feature(slug=uuid4().hex, name="Whiteboard")])
        session.add(room)
        session.flush()
        session.execute(text("DELETE FROM features WHERE id = :id"),
                        {"id": room.features[0].id})
        assert session.execute(resource_features.select()).first() is None
        assert session.get(Resource, room.id) is not None
        session.rollback()
