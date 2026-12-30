"""Caso de uso para consultar el perfil del usuario autenticado."""

from __future__ import annotations

from app.application.dtos.user_dtos import UserProfileOutput
from app.domain.exceptions.auth_exceptions import InvalidTokenException
from app.domain.repositories.user_repository import UserRepository


class GetProfileUseCase:
    """Obtiene el perfil público correspondiente al sujeto del token."""

    def __init__(self, user_repository: UserRepository) -> None:
        self._user_repository = user_repository

    def execute(self, user_id: int) -> UserProfileOutput:
        """Devuelve el perfil persistido o invalida la sesión si no existe."""
        user = self._user_repository.get_by_id(user_id)
        if user is None:
            raise InvalidTokenException
        return UserProfileOutput(
            id=user.id,
            email=user.email,
            role=user.role,
            created_at=user.created_at,
        )
