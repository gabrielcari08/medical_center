"""Caso de uso para listar usuarios desde administración."""

from __future__ import annotations

from app.application.dtos.user_dtos import UserSummaryOutput
from app.domain.repositories.user_repository import UserRepository


class ListUsersUseCase:
    """Devuelve todos los usuarios en formato resumido sin credenciales."""

    def __init__(self, user_repository: UserRepository) -> None:
        self._user_repository = user_repository

    def execute(self) -> list[UserSummaryOutput]:
        """Obtiene la lista completa ordenada por id, sin paginación ni filtros."""
        users = self._user_repository.list_all()
        return [UserSummaryOutput(id=user.id, email=user.email, role=user.role) for user in users]
