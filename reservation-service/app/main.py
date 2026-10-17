from fastapi import FastAPI

from app.modules.reservations.router import reservations_router

app = FastAPI(title="Allocat Reservation API", version="0.1.0")

app.include_router(reservations_router)


@app.get("/")
def service_info() -> dict[str, str]:
    return {"service": "reservation", "status": "running"}