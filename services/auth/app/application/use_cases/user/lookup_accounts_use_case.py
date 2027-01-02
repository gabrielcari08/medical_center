"""Caso de uso para consultar cuentas desde servicios internos."""

from __future__ import annotations

from app.application.dtos.internal_account_dtos import (
    AccountLookupInput,
    AccountLookupItem,
    AccountLookupOutput,
)
from app.domain.repositories.user_repository import UserRepository


class LookupAccountsUseCase:
    """Devuelve resúmenes mínimos de las cuentas existentes solicitadas."""

    def __init__(self, user_repository: UserRepository) -> None:
        self._user_repository = user_repository

    def execute(self, data: AccountLookupInput) -> AccountLookupOutput:
        """Consulta una vez el repositorio y devuelve cuentas ordenadas por id."""
        users = self._user_repository.get_by_ids(data.account_ids)
        sorted_users = sorted(
            (user for user in users if user.id is not None),
            key=lambda user: user.id,
        )
        return AccountLookupOutput(
            accounts=[
                AccountLookupItem(id=user.id, role=user.role)
                for user in sorted_users
            ]
        )
