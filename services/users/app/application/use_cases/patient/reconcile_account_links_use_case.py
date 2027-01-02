"""Caso de uso para reconciliar vínculos de cuenta con el directorio de auth."""

from __future__ import annotations

from dataclasses import dataclass

from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.account_directory import AccountDirectory
from services.users.app.domain.services.clock import Clock


@dataclass(frozen=True)
class ReconcileResult:
    """Resultado sanitizado de una ejecución de reconciliación."""

    checked: int
    revoked: int
    dependency_failed: bool = False


class ReconcileAccountLinksUseCase:
    """Revoca vínculos cuyo rol de paciente ya no existe en auth."""

    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        clock: Clock,
        batch_size: int,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self._patient_repository = patient_repository
        self._account_directory = account_directory
        self._clock = clock
        self._batch_size = batch_size

    def execute(self) -> ReconcileResult:
        """Consulta todos los lotes y luego aplica revocaciones condicionales."""
        bindings = self._patient_repository.list_linked_accounts()
        unique_account_ids = list(
            dict.fromkeys(binding.account_id for binding in bindings)
        )
        accounts_by_id = {}
        for start in range(0, len(unique_account_ids), self._batch_size):
            chunk = unique_account_ids[start : start + self._batch_size]
            accounts_by_id.update(self._account_directory.lookup(chunk))

        now = self._clock.now()
        pending_revocations = []
        for binding in bindings:
            descriptor = accounts_by_id.get(binding.account_id)
            if descriptor is None or not descriptor.has_patient_role:
                pending_revocations.append(binding)

        revoked = 0
        for binding in pending_revocations:
            if self._patient_repository.revoke_link_if_matches(
                binding.patient_id,
                binding.account_id,
                now,
            ):
                revoked += 1

        return ReconcileResult(
            checked=len(bindings),
            revoked=revoked,
            dependency_failed=False,
        )
