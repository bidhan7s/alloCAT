"""Argon2id password hashes and signed, short-lived access tokens."""

import re
from datetime import UTC, datetime

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings


ACCESS_TOKEN_SECONDS = 1800
TOKEN_ISSUER = "allocat-api"
TOKEN_AUDIENCE = "allocat-web"
MAX_BIGINT = 2**63 - 1
_SUBJECT_PATTERN = re.compile(r"[1-9][0-9]*\Z")
_password_hasher = PasswordHasher()
_dummy_hash = _password_hasher.hash("No account has this password.")


def hash_password(password: str) -> str:
    """Use this function for registration and trusted seed accounts."""
    return _password_hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    # Always perform a real Argon2id verification, even for an unknown email.
    try:
        valid = _password_hasher.verify(password_hash or _dummy_hash, password)
    except (VerificationError, InvalidHashError):
        return False
    return bool(valid) and password_hash is not None


def create_access_token(user_id: int) -> str:
    issued_at = int(datetime.now(UTC).timestamp())
    payload = {
        "sub": str(user_id),
        "iat": issued_at,
        "exp": issued_at + ACCESS_TOKEN_SECONDS,
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
    }
    return jwt.encode(payload, settings.require_jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> int | None:
    """Return the user ID, or None for invalid and -1 for expired tokens."""
    try:
        claims = jwt.decode(
            token,
            settings.require_jwt_secret(),
            algorithms=["HS256"],
            audience=TOKEN_AUDIENCE,
            issuer=TOKEN_ISSUER,
            options={
                "require": ["sub", "iat", "exp", "iss", "aud"],
                "verify_exp": False,
                "verify_iat": False,
            },
        )
    except jwt.InvalidTokenError:
        return None

    subject = claims.get("sub")
    issued_at = claims.get("iat")
    expires_at = claims.get("exp")
    if claims.get("aud") != TOKEN_AUDIENCE or claims.get("iss") != TOKEN_ISSUER:
        return None
    if not isinstance(subject, str) or not _SUBJECT_PATTERN.fullmatch(subject):
        return None
    if len(subject) > 19 or int(subject) > MAX_BIGINT:
        return None
    if type(issued_at) is not int or type(expires_at) is not int:
        return None
    now = int(datetime.now(UTC).timestamp())
    if issued_at < 0 or issued_at > now or expires_at != issued_at + ACCESS_TOKEN_SECONDS:
        return None
    if expires_at <= now:
        return -1
    return int(subject)
