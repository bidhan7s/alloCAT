from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings

settings.require_jwt_secret()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.backend_internal_token is None:
        raise RuntimeError("BACKEND_INTERNAL_TOKEN is required for API startup")
    yield


app = FastAPI(title="Allocat API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router)

