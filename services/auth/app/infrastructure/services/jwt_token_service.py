"""Implementación de emisión y validación de tokens JWT."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.config import ACCESS_TOKEN_TTL_MINUTES, JWT_ALGORITHM
from app.domain.entities.user import Role
from app.domain.exceptions.auth_exceptions import (
    InvalidTokenException,
    TokenExpiredException,
)
from app.domain.services.token_service import TokenPayload, TokenService

_REQUIRED_CLAIMS = ["sub", "role", "iat", "exp"]
_USER_ID_PATTERN = re.compile(r"^[1-9][0-9]*$")


class JwtTokenService(TokenService):
    """Servicio de tokens de acceso JWT firmados con HS256."""

    def __init__(
        self,
        secret: str,
        ttl: timedelta = timedelta(minutes=ACCESS_TOKEN_TTL_MINUTES),
    ) -> None:
        self._secret = secret
        self._ttl = ttl

    def issue(self, user_id: int, role: Role) -> str:
        """Emite un JWT con el identificador, rol y vigencia del usuario."""
        issued_at = datetime.now(UTC)
        claims = {
            "sub": str(user_id),
            "role": role.value,
            "iat": issued_at,
            "exp": issued_at + self._ttl,
        }
        return jwt.encode(claims, self._secret, algorithm=JWT_ALGORITHM)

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
        except InvalidTokenError as exc:
            raise InvalidTokenException from exc

        return self._build_payload(claims)

    def _build_payload(self, claims: dict[str, object]) -> TokenPayload:
        subject = claims.get("sub")
        if not isinstance(subject, str) or _USER_ID_PATTERN.fullmatch(subject) is None:
            raise InvalidTokenException

        raw_role = claims.get("role")
        if not isinstance(raw_role, str):
            raise InvalidTokenException
        try:
            role = Role(raw_role)
        except ValueError as exc:
            raise InvalidTokenException from exc

        expires_at_claim = claims.get("exp")
        if isinstance(expires_at_claim, bool) or not isinstance(expires_at_claim, int | float):
            raise InvalidTokenException

        return TokenPayload(
            user_id=int(subject),
            role=role,
            expires_at=datetime.fromtimestamp(expires_at_claim, tz=UTC),
        )
