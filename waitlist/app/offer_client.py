"""Bounded service-authenticated leave decisions from Reservation."""

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.errors import dependency_unavailable, waitlist_error
from app.internal_schemas import OfferLeaveResponse
from app.offer_binding import OfferBinding


def leave_unavailable():
    return dependency_unavailable(
        "OFFER_LEAVE_UNAVAILABLE", "The leave decision is unavailable. Please retry.",
    )


def request_offer_leave(binding: OfferBinding, client: httpx.Client, settings: Settings) -> str:
    if settings.reservation_internal_token is None:
        raise leave_unavailable()
    try:
        response = client.post(
            f"{settings.reservation_api_url}/api/v1/internal/offers/{binding.offer_id}/leave",
            headers={"Authorization": f"Service {settings.reservation_internal_token.get_secret_value()}"},
            json={"operationId": str(binding.operation_id), "entryId": str(binding.entry_id),
                  "userId": str(binding.user_id)},
            timeout=settings.reservation_timeout_seconds, follow_redirects=False,
        )
        payload = response.json()
        if (response.status_code == 409 and isinstance(payload, dict)
                and isinstance(payload.get("detail"), dict)
                and payload["detail"].get("code") == "OPERATION_CONFLICT"):
            raise waitlist_error(409, "OPERATION_CONFLICT", "The offer binding does not match.")
        if response.status_code != 200:
            raise ValueError("Unexpected leave decision status")
        result = OfferLeaveResponse.model_validate(payload)
        if (result.operation_id != binding.operation_id or result.entry_id != str(binding.entry_id)
                or result.offer_id != str(binding.offer_id)):
            raise ValueError("Mismatched leave decision")
        return result.outcome
    except (httpx.RequestError, ValueError, ValidationError) as exc:
        raise leave_unavailable() from exc
