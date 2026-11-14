"""Child-process test driver; hooks pause real HTTP without replacing responses."""

import os
import time
from pathlib import Path

import httpx

from app.core.config import Settings
from app.core.db import SessionLocal
from app.modules.reservations.offer_eligibility import has_offer_capacity
from app.modules.reservations.queue_processing import process_queue_operation


def main() -> None:
    phase = os.environ.get("OFFER_TEST_GATE", "")

    def pause() -> None:
        marker = Path(os.environ["OFFER_TEST_MARKER"])
        marker.write_text("paused")
        deadline = time.monotonic() + 20
        while not marker.with_suffix(".release").exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for test gate release")
            time.sleep(0.02)

    def before(request: httpx.Request) -> None:
        if phase == "before_ack" and request.url.path.endswith("/acknowledge"):
            pause()

    def after(response: httpx.Response) -> None:
        if phase == "after_ack" and response.request.url.path.endswith("/acknowledge") and response.status_code == 200:
            response.read()
            pause()

    with httpx.Client(trust_env=False, event_hooks={"request": [before], "response": [after]}) as client:
        process_queue_operation(
            int(os.environ["OFFER_TEST_OPERATION"]), SessionLocal, client, Settings(),
            cap_checker=has_offer_capacity,
        )


if __name__ == "__main__":
    main()
