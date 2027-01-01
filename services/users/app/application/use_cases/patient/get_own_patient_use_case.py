"""Caso de uso para la autoconsulta de un paciente autenticado."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientAccessRevokedException,
    PatientNotLinkedException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.account_directory import AccountDirectory


class GetOwnPatientUseCase:
    """Resuelve el paciente vinculado y verifica en vivo el rol actual."""

    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
    ) -> None:
        self._patient_repository = patient_repository
        self._account_directory = account_directory

    def execute(self, account_id: int) -> PatientOutput:
        """Devuelve el paciente propio o deniega según el vínculo y rol vivos."""
        patient = self._patient_repository.get_by_linked_account_id(account_id)
        if patient is None:
            raise PatientNotLinkedException

        accounts = self._account_directory.lookup([account_id])
        descriptor = accounts.get(account_id)
        if descriptor is None or not descriptor.has_patient_role:
            raise PatientAccessRevokedException

        return PatientOutput.model_validate(patient)
