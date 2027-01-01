"""Verificación local de tokens JWT emitidos por el servicio de auth."""

from __future__ import annotations

import re
from datetime import UTC, datetime

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from services.users.app.config import JWT_ALGORITHM
from services.users.app.domain.entities.patient import Role
from services.users.app.domain.exceptions.access_exceptions import (
    InvalidTokenException,
    TokenExpiredException,
)
from services.users.app.domain.services.token_verifier import TokenPayload, TokenVerifier

_REQUIRED_CLAIMS = ["sub", "role", "iat", "exp"]
_ACCOUNT_ID_PATTERN = re.compile(r"^[1-9][0-9]*$")


class JwtTokenService(TokenVerifier):
    """Verificador de JWT HS256 con el secreto compartido de autenticación."""

    def __init__(self, secret: str) -> None:
        self._secret = secret

    def verify(self, token: str) -> TokenPayload:
        """Valida el token y devuelve su contenido o una excepción de dominio."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[JWT_ALGORITHM],
                options={"require": _REQUIRED_CLAIMS},
            )
        except ExpiredSignatureError as exc:
            raise TokenExpiredException from exc
        except (InvalidTokenError, TypeError, ValueError) as exc:
            raise InvalidTokenException from exc

        if not isinstance(claims, dict):
            raise InvalidTokenException

        return self._build_payload(claims)

    def _build_payload(self, claims: dict[str, object]) -> TokenPayload:
        subject = claims.get("sub")
        if not isinstance(subject, str) or _ACCOUNT_ID_PATTERN.fullmatch(subject) is None:
            raise InvalidTokenException

        raw_role = claims.get("role")
        if not isinstance(raw_role, str):
            raise InvalidTokenException
        try:
            role = Role(raw_role)
        except ValueError as exc:
            raise InvalidTokenException from exc

        expires_at_claim = claims.get("exp")
        if isinstance(expires_at_claim, bool) or not isinstance(
            expires_at_claim, int | float
        ):
            raise InvalidTokenException
        try:
            expires_at = datetime.fromtimestamp(expires_at_claim, tz=UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise InvalidTokenException from exc

        return TokenPayload(
            account_id=int(subject),
            role=role,
            expires_at=expires_at,
        )
