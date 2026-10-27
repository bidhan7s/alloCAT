from fastapi import FastAPI

from app.auth import router as auth_router
from app.health import router as health_router
from app.router import router as waitlist_router


app = FastAPI(title="Allocat Waitlist Service", version="0.1.0")
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(waitlist_router)
