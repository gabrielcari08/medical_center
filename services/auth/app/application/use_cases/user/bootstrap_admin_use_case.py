"""Caso de uso para provisionar el administrador inicial fuera del registro público."""

from __future__ import annotations

from app.application.dtos.user_dtos import UserProfileOutput
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import DuplicateEmailException
from app.domain.repositories.user_repository import UserRepository
from app.domain.services.password_hasher import PasswordHasher


class BootstrapAdminUseCase:
    """Crea o recupera de forma idempotente la cuenta administradora inicial."""

    def __init__(
        self,
        user_repository: UserRepository,
        password_hasher: PasswordHasher,
    ) -> None:
        self._user_repository = user_repository
        self._password_hasher = password_hasher

    def execute(self, email: str, password: str) -> UserProfileOutput:
        """Crea un admin nuevo o devuelve el existente sin modificar su rol."""
        normalized_email = email.strip().lower()
        existing = self._user_repository.get_by_email(normalized_email)
        if existing is not None:
            if existing.role is Role.ADMIN:
                return self._to_profile(existing)
            raise DuplicateEmailException

        password_hash = self._password_hasher.hash(password)
        candidate = User(
            id=None,
            email=normalized_email,
            password_hash=password_hash,
            role=Role.ADMIN,
            created_at=None,
        )
        persisted = self._user_repository.add(candidate)
        return self._to_profile(persisted)

    @staticmethod
    def _to_profile(user: User) -> UserProfileOutput:
        return UserProfileOutput(
            id=user.id,
            email=user.email,
            role=user.role,
            created_at=user.created_at,
        )
