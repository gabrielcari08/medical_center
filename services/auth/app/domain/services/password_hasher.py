"""Contrato para el hash y verificación de contraseñas."""

from __future__ import annotations

from abc import ABC, abstractmethod


class PasswordHasher(ABC):
    """Interfaz abstracta de hashing de contraseñas."""

    @abstractmethod
    def hash(self, password: str) -> str:
        """Genera un hash seguro a partir de una contraseña en texto plano."""

    @abstractmethod
    def verify(self, password_hash: str, password: str) -> bool:
        """Verifica si una contraseña coincide con un hash almacenado."""
