"""Pruebas unitarias del servicio de verificación local de JWT."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from services.users.app.config import JWT_ALGORITHM
from services.users.app.domain.entities.patient import Role
from services.users.app.domain.exceptions.access_exceptions import (
    InvalidTokenException,
    TokenExpiredException,
)
from services.users.app.domain.services.token_verifier import TokenVerifier
from services.users.app.infrastructure.services.jwt_token_service import JwtTokenService

SECRET = "a-test-users-jwt-secret-with-at-least-64-characters-for-tests-1234567890"
OTHER_SECRET = "another-test-users-jwt-secret-with-at-least-64-characters-1234567890"


def build_claims(**overrides: object) -> dict[str, object]:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": "42",
        "role": Role.DOCTOR.value,
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }
    claims.update(overrides)
    return claims


def encode_claims(claims: dict[str, object], secret: str = SECRET) -> str:
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def test_service_implements_token_verifier_contract() -> None:
    service = JwtTokenService(SECRET)

    assert isinstance(service, TokenVerifier)


def test_service_never_exposes_token_issue_operation() -> None:
    service = JwtTokenService(SECRET)

    assert not hasattr(service, "issue")


@pytest.mark.parametrize("role", list(Role))
def test_verify_returns_payload_for_valid_token_with_each_role(role: Role) -> None:
    service = JwtTokenService(SECRET)
    token = encode_claims(build_claims(role=role.value))

    payload = service.verify(token)

    assert payload.account_id == 42
    assert payload.role is role
    assert payload.expires_at.tzinfo is UTC


def test_verify_returns_utc_expiry_from_exp_claim() -> None:
    service = JwtTokenService(SECRET)
    expires_at = int(datetime(2030, 5, 6, 7, 8, 9, tzinfo=UTC).timestamp())
    token = encode_claims(build_claims(exp=expires_at))

    payload = service.verify(token)

    assert payload.expires_at == datetime(2030, 5, 6, 7, 8, 9, tzinfo=UTC)
    assert payload.expires_at.utcoffset().total_seconds() == 0


def test_verify_returns_immutable_payload() -> None:
    payload = JwtTokenService(SECRET).verify(encode_claims(build_claims()))

    with pytest.raises(AttributeError):
        payload.account_id = 7


def test_verify_rejects_expired_token_with_specific_exception() -> None:
    service = JwtTokenService(SECRET)
    now = datetime.now(UTC)
    token = encode_claims(
        build_claims(
            iat=now - timedelta(hours=1),
            exp=now - timedelta(seconds=1),
        )
    )

    with pytest.raises(TokenExpiredException):
        service.verify(token)


def test_verify_rejects_token_signed_with_wrong_secret() -> None:
    service = JwtTokenService(OTHER_SECRET)
    token = encode_claims(build_claims())

    with pytest.raises(InvalidTokenException):
        service.verify(token)


def test_verify_rejects_tampered_payload() -> None:
    service = JwtTokenService(SECRET)
    header, payload, signature = encode_claims(build_claims()).split(".")
    replacement = "A" if not payload.startswith("A") else "B"
    tampered = f"{header}.{replacement}{payload[1:]}.{signature}"

    with pytest.raises(InvalidTokenException):
        service.verify(tampered)


def test_verify_rejects_tampered_signature() -> None:
    service = JwtTokenService(SECRET)
    header, payload, signature = encode_claims(build_claims()).split(".")
    replacement = "A" if not signature.startswith("A") else "B"
    tampered = f"{header}.{payload}.{replacement}{signature[1:]}"

    with pytest.raises(InvalidTokenException):
        service.verify(tampered)


@pytest.mark.parametrize("token", ["", "not-a-jwt", "a.b.c", "a.b.c.d", "...."])
def test_verify_rejects_malformed_tokens(token: str) -> None:
    service = JwtTokenService(SECRET)

    with pytest.raises(InvalidTokenException):
        service.verify(token)


@pytest.mark.parametrize("missing_claim", ["sub", "role", "iat", "exp"])
def test_verify_rejects_tokens_missing_required_claims(missing_claim: str) -> None:
    claims = build_claims()
    del claims[missing_claim]
    service = JwtTokenService(SECRET)

    with pytest.raises(InvalidTokenException):
        service.verify(encode_claims(claims))


@pytest.mark.parametrize(
    "subject",
    ["abc", "12.5", "0", "01", "-3", "+3", " 3", "3 ", "", 123, None, True],
)
def test_verify_rejects_invalid_subject(subject: object) -> None:
    service = JwtTokenService(SECRET)
    token = encode_claims(build_claims(sub=subject))

    with pytest.raises(InvalidTokenException):
        service.verify(token)


@pytest.mark.parametrize(
    "role",
    ["superadmin", "ADMIN", "Doctor", "", 1, None, ["admin"]],
)
def test_verify_rejects_invalid_role(role: object) -> None:
    service = JwtTokenService(SECRET)
    token = encode_claims(build_claims(role=role))

    with pytest.raises(InvalidTokenException):
        service.verify(token)


def test_verify_rejects_non_object_claims_payload() -> None:
    service = JwtTokenService(SECRET)
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "HS256", "typ": "JWT"}).encode()
    ).rstrip(b"=")
    payload = base64.urlsafe_b64encode(
        json.dumps(["not", "an", "object"]).encode()
    ).rstrip(b"=")
    signing_input = f"{header.decode()}.{payload.decode()}"
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET.encode(), signing_input.encode(), hashlib.sha256).digest()
    ).rstrip(b"=")
    token = f"{signing_input}.{signature.decode()}"

    with pytest.raises(InvalidTokenException):
        service.verify(token)


def test_verify_rejects_other_hmac_algorithms() -> None:
    service = JwtTokenService(SECRET)

    for algorithm in ("HS384", "HS512"):
        token = jwt.encode(build_claims(), SECRET, algorithm=algorithm)
        with pytest.raises(InvalidTokenException):
            service.verify(token)


def test_verify_rejects_unsigned_alg_none_token() -> None:
    service = JwtTokenService(SECRET)
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "none", "typ": "JWT"}).encode()
    ).rstrip(b"=")
    payload = base64.urlsafe_b64encode(
        json.dumps(build_claims(), default=str).encode()
    ).rstrip(b"=")
    token = f"{header.decode()}.{payload.decode()}."

    with pytest.raises(InvalidTokenException):
        service.verify(token)


def test_verify_does_not_include_secret_in_errors_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    service = JwtTokenService(SECRET)
    token = encode_claims(build_claims(), secret=OTHER_SECRET)

    with caplog.at_level("DEBUG"), pytest.raises(InvalidTokenException) as exc_info:
        service.verify(token)

    assert SECRET not in str(exc_info.value)
    assert OTHER_SECRET not in str(exc_info.value)
    assert not caplog.records
