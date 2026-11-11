from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.auth import router as auth_router
from app.config import get_settings
from app.health import router as health_router
from app.internal_router import router as internal_waitlist_router
from app.router import router as waitlist_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_settings().internal_token is None:
        raise RuntimeError("WAITLIST_INTERNAL_TOKEN is required for API startup")
    yield


app = FastAPI(title="Allocat Waitlist Service", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(waitlist_router)
app.include_router(internal_waitlist_router)
