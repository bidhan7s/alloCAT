"""Persistence for new resources."""

from sqlalchemy.orm import Session

from app.models.resource import Resource
from app.modules.resources.creation_schemas import ResourceCreate


def add_resource(db: Session, body: ResourceCreate) -> Resource:
    resource = Resource(**body.model_dump())
    try:
        db.add(resource)
        db.commit()
        db.refresh(resource)
    except Exception:
        db.rollback()
        raise
    return resource
