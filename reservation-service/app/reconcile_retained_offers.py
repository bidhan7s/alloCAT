"""Explicit cutover preflight; output counts only, never enable claims."""

import json
from dataclasses import asdict

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.modules.reservations.retained_offers import reconcile_retained_offers


def main() -> int:
    settings = get_settings()
    if settings.reservation_claims_enabled:
        print("Preflight refused: RESERVATION_CLAIMS_ENABLED must be false.")
        return 1
    try:
        with httpx.Client(trust_env=False) as client:
            result = reconcile_retained_offers(SessionLocal, client, settings)
    except SQLAlchemyError:
        print("Preflight incomplete: local storage is unavailable. Keep claims disabled.")
        return 1
    print(json.dumps(asdict(result), sort_keys=True))
    print("Claims remain disabled. This snapshot does not verify peer cutover or enable claims.")
    return 1 if result.unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main())
