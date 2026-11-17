from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.health import router as health_router
from app.internal_offer_router import router as internal_offer_router
from app.modules.notifications.router import notifications_router
from app.modules.reservations.router import reservations_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.backend_internal_token is None or settings.waitlist_internal_token is None:
        raise RuntimeError("BACKEND_INTERNAL_TOKEN and WAITLIST_INTERNAL_TOKEN are required for startup")
    yield


app = FastAPI(title="Allocat Reservation API", version="0.1.0", lifespan=lifespan)

app.include_router(health_router)
app.include_router(reservations_router)
app.include_router(internal_offer_router)
app.include_router(notifications_router)


@app.get("/")
def service_info() -> dict[str, str]:
    return {"service": "reservation", "status": "running"}

