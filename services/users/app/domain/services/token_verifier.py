"""Contrato para verificar tokens de acceso emitidos por auth."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from services.users.app.domain.entities.patient import Role


@dataclass(frozen=True)
class TokenPayload:
    """Contenido validado de un token de acceso de usuario."""

    account_id: int
    role: Role
    expires_at: datetime


class TokenVerifier(ABC):
    """Interfaz abstracta de verificación local de tokens."""

    @abstractmethod
    def verify(self, token: str) -> TokenPayload:
        """Valida el token y devuelve su contenido o lanza una excepción de dominio."""
