"""Validate the JSON contract shared with the React authentication forms."""

from dataclasses import dataclass
from json import JSONDecodeError

from email_validator import EmailNotValidError, validate_email
from fastapi import Request

from app.modules.auth.errors import auth_error, field_error


@dataclass(frozen=True)
class RegistrationData:
    name: str
    email: str
    password: str


@dataclass(frozen=True)
class LoginData:
    email: str
    password: str


async def _json_object(request: Request) -> dict[str, object]:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise auth_error(415, "UNSUPPORTED_MEDIA_TYPE", "Send the request as application/json.")
    try:
        body = await request.json()
    except (JSONDecodeError, UnicodeDecodeError) as exc:
        raise auth_error(
            422,
            "VALIDATION_ERROR",
            "Check the highlighted fields.",
            [field_error("body", "INVALID_JSON", "Request body must be valid JSON.")],
        ) from exc
    if not isinstance(body, dict):
        raise auth_error(
            422,
            "VALIDATION_ERROR",
            "Check the highlighted fields.",
            [field_error("body", "INVALID_TYPE", "Request body must be a JSON object.")],
        )
    return body


def _required_text(
    body: dict[str, object],
    field: str,
    required_message: str,
    errors: list[dict[str, str]],
) -> str | None:
    if field not in body:
        errors.append(field_error(field, "REQUIRED", required_message))
        return None
    value = body[field]
    if not isinstance(value, str):
        errors.append(field_error(field, "INVALID_TYPE", "This field must be text."))
        return None
    return value


def _name(body: dict[str, object], errors: list[dict[str, str]]) -> str | None:
    value = _required_text(body, "name", "Enter your name.", errors)
    if value is None:
        return None
    name = value.strip()
    if not name:
        errors.append(field_error("name", "REQUIRED", "Enter your name."))
    elif len(name) > 100:
        errors.append(field_error("name", "TOO_LONG", "Name must be 100 characters or fewer."))
    else:
        return name
    return None


def _email(body: dict[str, object], errors: list[dict[str, str]]) -> str | None:
    value = _required_text(body, "email", "Enter your email address.", errors)
    if value is None:
        return None
    email = value.strip().lower()
    if not email:
        errors.append(field_error("email", "REQUIRED", "Enter your email address."))
        return None
    if len(email) > 254:
        errors.append(field_error("email", "TOO_LONG", "Email must be 254 characters or fewer."))
        return None
    try:
        email = validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        errors.append(field_error("email", "INVALID_FORMAT", "Enter a valid email address."))
        return None
    if len(email) > 254:
        errors.append(field_error("email", "TOO_LONG", "Email must be 254 characters or fewer."))
        return None
    return email


def _password(
    body: dict[str, object],
    minimum: int,
    errors: list[dict[str, str]],
    required_message: str = "Enter a password.",
) -> str | None:
    value = _required_text(body, "password", required_message, errors)
    if value is None:
        return None
    if not value:
        errors.append(field_error("password", "REQUIRED", required_message))
    elif len(value) < minimum:
        errors.append(field_error("password", "TOO_SHORT", "Use at least 15 characters."))
    elif len(value) > 128:
        errors.append(field_error("password", "TOO_LONG", "Use 128 characters or fewer."))
    else:
        return value
    return None


def _unexpected_fields(
    body: dict[str, object],
    allowed: set[str],
    errors: list[dict[str, str]],
) -> None:
    for field in body:
        if field not in allowed:
            errors.append(field_error(field, "UNEXPECTED_FIELD", "This field is not allowed."))


async def registration_data(request: Request) -> RegistrationData:
    body = await _json_object(request)
    errors: list[dict[str, str]] = []
    name = _name(body, errors)
    email = _email(body, errors)
    password = _password(body, 15, errors)
    # Public registration ignores role even if the browser sends a non-string value.
    _unexpected_fields(body, {"name", "email", "password", "role"}, errors)
    if errors:
        raise auth_error(422, "VALIDATION_ERROR", "Check the highlighted fields.", errors)
    assert name is not None and email is not None and password is not None
    return RegistrationData(name=name, email=email, password=password)


async def login_data(request: Request) -> LoginData:
    body = await _json_object(request)
    errors: list[dict[str, str]] = []
    email = _email(body, errors)
    password = _password(body, 1, errors, "Enter your password.")
    _unexpected_fields(body, {"email", "password"}, errors)
    if errors:
        raise auth_error(422, "VALIDATION_ERROR", "Check the highlighted fields.", errors)
    assert email is not None and password is not None
    return LoginData(email=email, password=password)
