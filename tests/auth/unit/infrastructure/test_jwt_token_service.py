"""Pruebas unitarias del servicio de tokens JWT."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from app.config import ACCESS_TOKEN_TTL_MINUTES, JWT_ALGORITHM
from app.domain.entities.user import Role
from app.domain.exceptions.auth_exceptions import (
    InvalidTokenException,
    TokenExpiredException,
)
from app.domain.services.token_service import TokenService
from app.infrastructure.services.jwt_token_service import JwtTokenService

SECRET = "a-test-jwt-secret-with-at-least-64-characters-for-hs512-tests-1234567890"
OTHER_SECRET = "another-test-jwt-secret-with-at-least-64-characters-for-tests-1234567"


def build_claims(**overrides: object) -> dict[str, object]:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": "42",
        "role": Role.DOCTOR.value,
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_TTL_MINUTES),
    }
    claims.update(overrides)
    return claims


def encode_claims(claims: dict[str, object], secret: str = SECRET) -> str:
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def test_service_implements_token_service_contract() -> None:
    service = JwtTokenService(SECRET)

    assert isinstance(service, TokenService)


def test_issue_includes_expected_claims_and_ttl() -> None:
    service = JwtTokenService(SECRET)

    token = service.issue(42, Role.DOCTOR)

    claims = jwt.decode(
        token,
        SECRET,
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "role", "iat", "exp"]},
    )
    assert claims["sub"] == "42"
    assert isinstance(claims["sub"], str)
    assert claims["role"] == "doctor"
    assert claims["exp"] - claims["iat"] == ACCESS_TOKEN_TTL_MINUTES * 60


def test_verify_returns_payload_for_valid_token() -> None:
    service = JwtTokenService(SECRET)
    token = service.issue(42, Role.DOCTOR)

    payload = service.verify(token)

    assert payload.user_id == 42
    assert payload.role is Role.DOCTOR
    assert payload.expires_at.tzinfo is UTC


def test_verify_uses_configured_ttl() -> None:
    service = JwtTokenService(SECRET, ttl=timedelta(minutes=5))

    token = service.issue(7, Role.PATIENT)

    claims = jwt.decode(token, SECRET, algorithms=[JWT_ALGORITHM])
    assert claims["exp"] - claims["iat"] == 300


def test_verify_rejects_expired_token() -> None:
    service = JwtTokenService(SECRET, ttl=timedelta(seconds=-1))
    token = service.issue(42, Role.DOCTOR)

    with pytest.raises(TokenExpiredException):
        service.verify(token)


def test_verify_rejects_tampered_token() -> None:
    service = JwtTokenService(SECRET)
    header, payload, signature = service.issue(42, Role.DOCTOR).split(".")

    tampered = f"{header}.{'A' if payload[0] != 'A' else 'B'}{payload[1:]}.{signature}"

    with pytest.raises(InvalidTokenException):
        service.verify(tampered)


def test_verify_rejects_token_signed_with_wrong_secret() -> None:
    issuer = JwtTokenService(SECRET)
    verifier = JwtTokenService(OTHER_SECRET)

    with pytest.raises(InvalidTokenException):
        verifier.verify(issuer.issue(42, Role.DOCTOR))


@pytest.mark.parametrize("token", ["", "not-a-jwt", "a.b.c", "a.b.c.d"])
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


def test_verify_rejects_invalid_role() -> None:
    service = JwtTokenService(SECRET)
    token = encode_claims(build_claims(role="superadmin"))

    with pytest.raises(InvalidTokenException):
        service.verify(token)


@pytest.mark.parametrize("subject", ["abc", "12.5", "0", "-3", "", 123, None])
def test_verify_rejects_invalid_subject(subject: object) -> None:
    service = JwtTokenService(SECRET)
    token = encode_claims(build_claims(sub=subject))

    with pytest.raises(InvalidTokenException):
        service.verify(token)


def test_verify_only_accepts_hs256_custom_algorithm() -> None:
    service = JwtTokenService(SECRET)
    token = jwt.encode(build_claims(), SECRET, algorithm="HS512")

    with pytest.raises(InvalidTokenException):
        service.verify(token)
