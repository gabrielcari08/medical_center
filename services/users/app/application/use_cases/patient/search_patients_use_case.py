"""Caso de uso para buscar pacientes activos."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import (
    PatientOutput,
    SearchPatientsQuery,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository


def _normalize_term(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


class SearchPatientsUseCase:
    """Delega la búsqueda en el repositorio y mapea los resultados."""

    def __init__(self, patient_repository: PatientRepository) -> None:
        self._patient_repository = patient_repository

    def execute(self, query: SearchPatientsQuery) -> list[PatientOutput]:
        """Busca pacientes activos con los criterios normalizados."""
        patients = self._patient_repository.search(
            _normalize_term(query.dni),
            _normalize_term(query.first_name),
            _normalize_term(query.last_name),
        )
        return [PatientOutput.model_validate(patient) for patient in patients]
