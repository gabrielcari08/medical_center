"""Contrato de persistencia para usuarios."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.entities.user import Role, User


class UserRepository(ABC):
    """Interfaz abstracta de acceso y persistencia de usuarios."""

    @abstractmethod
    def get_by_id(self, user_id: int) -> User | None:
        """Devuelve el usuario por identificador o None si no existe."""

    @abstractmethod
    def get_by_email(self, email: str) -> User | None:
        """Devuelve el usuario por email normalizado o None si no existe."""

    @abstractmethod
    def list_all(self) -> list[User]:
        """Devuelve todos los usuarios ordenados por identificador."""

    @abstractmethod
    def add(self, user: User) -> User:
        """Persiste un usuario nuevo y devuelve la entidad persistida."""

    @abstractmethod
    def save(self, user: User) -> User:
        """Actualiza un usuario persistido y devuelve la entidad guardada."""

    @abstractmethod
    def count_users_with_role_for_update(self, role: Role) -> int:
        """Cuenta usuarios con el rol indicado bloqueando sus filas en la transacción."""
