"""Entidad de usuario y roles del dominio de autenticación."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

_EMAIL_PATTERN = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)


class Role(StrEnum):
    """Roles soportados por el sistema."""

    ADMIN = "admin"
    RECEPTIONIST = "receptionist"
    PATIENT = "patient"
    DOCTOR = "doctor"


@dataclass
class User:
    """Cuenta de usuario con invariantes de dominio."""

    id: int | None
    email: str
    password_hash: str
    role: Role
    created_at: datetime | None

    def __post_init__(self) -> None:
        self._validate_email()
        self._validate_password_hash()
        self._validate_role()
        self._validate_id()
        self._validate_created_at()
        self._validate_persistence_state()

    def _validate_email(self) -> None:
        if not isinstance(self.email, str) or not self.email:
            raise ValueError("email must be a non-empty string")
        if self.email != self.email.lower():
            raise ValueError("email must be normalized to lower case")
        if _EMAIL_PATTERN.fullmatch(self.email) is None:
            raise ValueError("email must have a valid format")

    def _validate_password_hash(self) -> None:
        if not isinstance(self.password_hash, str) or not self.password_hash.strip():
            raise ValueError("password_hash must be a non-empty string")

    def _validate_role(self) -> None:
        if not isinstance(self.role, Role):
            raise ValueError("role must be a valid Role")

    def _validate_id(self) -> None:
        if self.id is None:
            return
        if isinstance(self.id, bool) or not isinstance(self.id, int):
            raise ValueError("id must be an integer")
        if self.id <= 0:
            raise ValueError("id must be positive")

    def _validate_created_at(self) -> None:
        if self.created_at is None:
            return
        if not isinstance(self.created_at, datetime):
            raise ValueError("created_at must be a datetime")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")

    def _validate_persistence_state(self) -> None:
        if (self.id is None) != (self.created_at is None):
            raise ValueError("id and created_at must be both set or both unset")

    def change_role(self, new_role: Role) -> None:
        """Actualiza el rol del usuario validando que sea un rol permitido."""
        if not isinstance(new_role, Role):
            raise ValueError("role must be a valid Role")
        self.role = new_role
