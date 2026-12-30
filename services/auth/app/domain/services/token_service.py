"""Contrato para la emisión y validación de tokens de acceso."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from app.domain.entities.user import Role


@dataclass(frozen=True)
class TokenPayload:
    """Datos validados que identifican una sesión a partir de un token."""

    user_id: int
    role: Role
    expires_at: datetime


class TokenService(ABC):
    """Interfaz abstracta de emisión y verificación de tokens."""

    @abstractmethod
    def issue(self, user_id: int, role: Role) -> str:
        """Emite un token de acceso para el usuario y su rol actual."""

    @abstractmethod
    def verify(self, token: str) -> TokenPayload:
        """Valida el token y devuelve su contenido o lanza una excepción de dominio."""
