"""Caso de uso para consultar la elegibilidad interna de un paciente."""

from __future__ import annotations

from services.users.app.application.dtos.appointment_dtos import (
    PatientEligibilityOutput,
)
from services.users.app.domain.entities.patient import PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository


class GetPatientEligibilityUseCase:
    """Expone solo identificador y estado activo de un paciente."""

    def __init__(self, patient_repository: PatientRepository) -> None:
        self._patient_repository = patient_repository

    def execute(self, patient_id: int) -> PatientEligibilityOutput:
        """Devuelve la elegibilidad o lanza PatientNotFoundException."""
        patient = self._patient_repository.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundException

        return PatientEligibilityOutput(
            patient_id=patient.id,
            is_active=patient.status is PatientStatus.ACTIVE,
        )
