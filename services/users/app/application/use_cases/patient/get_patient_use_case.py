"""Caso de uso para consultar un paciente por identificador."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository


class GetPatientUseCase:
    """Consulta un paciente activo o inactivo por su identificador."""

    def __init__(self, patient_repository: PatientRepository) -> None:
        self._patient_repository = patient_repository

    def execute(self, patient_id: int) -> PatientOutput:
        """Devuelve el paciente o lanza PatientNotFoundException."""
        patient = self._patient_repository.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundException
        return PatientOutput.model_validate(patient)
