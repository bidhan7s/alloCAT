from fastapi import FastAPI

app = FastAPI(title="Allocat Reservation API", version="0.1.0")


@app.get("/")
def service_info() -> dict[str, str]:
    return {"service": "reservation", "status": "running"}
