"""Caso de uso para asignar roles desde administración."""

from __future__ import annotations

from app.application.dtos.user_dtos import UserSummaryOutput
from app.domain.entities.user import Role
from app.domain.exceptions.user_exceptions import (
    LastAdminProtectionException,
    SelfRoleChangeException,
    UserNotFoundException,
)
from app.domain.repositories.user_repository import UserRepository


class AssignRoleUseCase:
    """Cambia el rol de un usuario protegiendo al último administrador."""

    def __init__(self, user_repository: UserRepository) -> None:
        self._user_repository = user_repository

    def execute(
        self,
        target_user_id: int,
        new_role: Role,
        acting_user_id: int,
    ) -> UserSummaryOutput:
        """Valida reglas de autoadministración y persistencia del nuevo rol."""
        if target_user_id == acting_user_id:
            raise SelfRoleChangeException

        # Bloquea las filas admin antes de leer el objetivo para serializar cambios.
        admin_count = self._user_repository.count_users_with_role_for_update(Role.ADMIN)

        target = self._user_repository.get_by_id(target_user_id)
        if target is None:
            raise UserNotFoundException

        if target.role == new_role:
            return UserSummaryOutput(
                id=target.id,
                email=target.email,
                role=target.role,
            )

        if target.role == Role.ADMIN and new_role != Role.ADMIN and admin_count <= 1:
            raise LastAdminProtectionException

        target.change_role(new_role)
        saved = self._user_repository.save(target)
        return UserSummaryOutput(id=saved.id, email=saved.email, role=saved.role)
