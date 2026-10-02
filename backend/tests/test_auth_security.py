"""Real password hashing and deterministic JWT validation checks."""

from datetime import datetime

import jwt
import pytest

from app.modules.auth import security

TEST_SECRET = "authentication-tests-only-secret-" * 2
NOW = 1_900_000_000


@pytest.fixture
def token_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(NOW, tz=tz)

    monkeypatch.setattr(security, "datetime", FrozenDateTime)
    monkeypatch.setattr(security.settings, "jwt_secret", TEST_SECRET)


def claims(**overrides) -> dict:
    return {
        "sub": "42", "iat": NOW, "exp": NOW + 1800,
        "iss": "allocat-api", "aud": "allocat-web", **overrides,
    }


def test_password_is_salted_and_preserves_spaces_case_and_unicode() -> None:
    password = " A long passphrase é "
    first = security.hash_password(password)
    second = security.hash_password(password)
    assert first.startswith("$argon2id$")
    assert first != second
    assert security.verify_password(first, password)
    for changed in (password.strip(), password.lower(), " A long passphrase e "):
        assert not security.verify_password(first, changed)


@pytest.mark.parametrize("stored_hash", [None, "not-a-password-hash"])
def test_missing_or_malformed_password_hash_never_authenticates(stored_hash: str | None) -> None:
    assert not security.verify_password(stored_hash, "No account has this password.")


def test_issued_token_has_required_claims_and_round_trips(token_clock: None) -> None:
    token = security.create_access_token(42)
    decoded = jwt.decode(
        token, TEST_SECRET, algorithms=["HS256"], audience="allocat-web", issuer="allocat-api",
        options={"verify_iat": False, "verify_exp": False},
    )
    assert decoded == claims()
    assert jwt.get_unverified_header(token)["alg"] == "HS256"
    assert security.decode_access_token(token) == 42


@pytest.mark.parametrize("missing", ["sub", "iat", "exp", "iss", "aud"])
def test_required_claim_cannot_be_omitted(token_clock: None, missing: str) -> None:
    payload = claims()
    del payload[missing]
    assert security.decode_access_token(jwt.encode(payload, TEST_SECRET, algorithm="HS256")) is None


@pytest.mark.parametrize("overrides", [
    {"iss": "another-api"}, {"aud": "another-app"},
    {"sub": "0"}, {"sub": "-1"}, {"sub": "042"}, {"sub": 42},
    {"sub": str(2**63)}, {"sub": "not-an-id"},
    {"iat": NOW + 1, "exp": NOW + 1801}, {"iat": True},
    {"exp": float(NOW + 1800)}, {"exp": NOW + 1801},
])
def test_invalid_claims_are_rejected(token_clock: None, overrides: dict) -> None:
    token = jwt.encode(claims(**overrides), TEST_SECRET, algorithm="HS256")
    assert security.decode_access_token(token) is None


@pytest.mark.parametrize("algorithm,secret", [
    ("HS256", "another-test-signing-secret-" * 2), ("HS384", TEST_SECRET),
])
def test_wrong_signature_or_algorithm_is_rejected(
    token_clock: None, algorithm: str, secret: str
) -> None:
    assert security.decode_access_token(jwt.encode(claims(), secret, algorithm=algorithm)) is None


def test_malformed_token_is_rejected(token_clock: None) -> None:
    assert security.decode_access_token("not.a.jwt") is None


@pytest.mark.parametrize("expires_in,expected", [(1, 42), (0, -1), (-1, -1)])
def test_token_expiration_boundary(token_clock: None, expires_in: int, expected: int) -> None:
    token = jwt.encode(
        claims(iat=NOW + expires_in - 1800, exp=NOW + expires_in), TEST_SECRET, algorithm="HS256"
    )
    assert security.decode_access_token(token) == expected
