"""Caso de uso para listar pacientes."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.repositories.patient_repository import PatientRepository


class ListPatientsUseCase:
    """Delega el listado en el repositorio y mapea los resultados."""

    def __init__(self, patient_repository: PatientRepository) -> None:
        self._patient_repository = patient_repository

    def execute(self, include_inactive: bool) -> list[PatientOutput]:
        """Lista pacientes según la inclusión de inactivos indicada."""
        patients = self._patient_repository.list_all(include_inactive)
        return [PatientOutput.model_validate(patient) for patient in patients]
