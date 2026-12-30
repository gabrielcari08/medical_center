"""Caso de uso para el registro público de usuarios."""

from __future__ import annotations

from app.application.dtos.user_dtos import RegisterUserInput, UserProfileOutput
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import DuplicateEmailException
from app.domain.repositories.user_repository import UserRepository
from app.domain.services.password_hasher import PasswordHasher


class RegisterUserUseCase:
    """Registra una cuenta nueva con el rol por defecto de paciente."""

    def __init__(
        self,
        user_repository: UserRepository,
        password_hasher: PasswordHasher,
    ) -> None:
        self._user_repository = user_repository
        self._password_hasher = password_hasher

    def execute(self, data: RegisterUserInput) -> UserProfileOutput:
        """Valida duplicados, almacena el hash y devuelve el perfil público."""
        email = data.email.strip().lower()
        if self._user_repository.get_by_email(email) is not None:
            raise DuplicateEmailException

        password_hash = self._password_hasher.hash(data.password)
        new_user = User(
            id=None,
            email=email,
            password_hash=password_hash,
            role=Role.PATIENT,
            created_at=None,
        )
        try:
            persisted = self._user_repository.add(new_user)
        except DuplicateEmailException as exc:
            raise DuplicateEmailException from exc

        return UserProfileOutput(
            id=persisted.id,
            email=persisted.email,
            role=persisted.role,
            created_at=persisted.created_at,
        )
