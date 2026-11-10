from fastapi import APIRouter

from app.core.health import router as health_router
from app.modules.auth.router import auth_router, users_router
from app.modules.internal.router import router as internal_router
from app.modules.reservations.router import reservations_router
from app.modules.resources.router import router as resources_router
from app.modules.resources.creation_router import router as resource_creation_router
from app.modules.resources.browse_router import router as resource_browse_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(internal_router)
api_router.include_router(reservations_router)
api_router.include_router(resources_router)
api_router.include_router(resource_creation_router)
api_router.include_router(resource_browse_router)
